# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Regression tests for Mali Phase 4 rolling performance flight recorder."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

RECORDER_TEST_SRC = r'''
#include <assert.h>
#include <stdio.h>
#include "vk_perf_recorder_core.h"

static void push_frame(vk_rec_ring_t *r, uint64_t f, uint64_t disp_ms, uint64_t wall_ms, uint64_t gbusy_ms) {
    vk_rec_frame_t *s = vk_rec_slot(r, f);
    s->t_rel_ns = f * 16640000ull;
    s->disp_iv_ns = disp_ms * 1000000ull;
    s->wall_ns = wall_ms * 1000000ull;
    s->gpu_busy_ns = gbusy_ms * 1000000ull;
    s->gpu_span_ns = s->gpu_busy_ns;
    s->draws = 420;
    s->passes = 32;
}

int main(void) {
    vk_rec_ring_t ring;
    vk_rec_ring_init(&ring);
    vk_rec_incident_t inc;

    // 1. Steady 60 fps frames never trigger an incident.
    for (uint64_t f = 0; f < 40; f++) {
        push_frame(&ring, f, 16, 16, 12);
        assert(vk_rec_on_finalize(&ring, f, &inc) == 0);
    }
    assert(ring.dropped_frames == 0);

    // 2. Single shader-compile drop at frame 40 captures 12 pre + drop + 6 post = 19 frames.
    push_frame(&ring, 40, 33, 34, 12);
    vk_rec_slot(&ring, 40)->pipes_new = 2;
    assert(vk_rec_on_finalize(&ring, 40, &inc) == 0);
    assert(ring.win_open == 1);

    int emitted = 0;
    for (uint64_t f = 41; f <= 46; f++) {
        push_frame(&ring, f, 16, 16, 12);
        emitted = vk_rec_on_finalize(&ring, f, &inc);
        if (f < 46) assert(emitted == 0);
    }
    assert(emitted == 1);
    assert(inc.incident_id == 1);
    assert(inc.trigger_frame == 40);
    assert(inc.drop_count == 1);
    assert(inc.primary_cat == VK_RC_SHADER_PIPE);
    assert(inc.count == (uint32_t)(VK_REC_PRE + 1 + VK_REC_POST));
    assert(inc.frames[0].frame == 28);
    assert(inc.frames[inc.count - 1].frame == 46);
    assert(inc.frames[VK_REC_PRE].is_drop == 1);
    assert(inc.frames[VK_REC_PRE].category == VK_RC_SHADER_PIPE);

    // 3. Two nearby drops (frame 80 and frame 84) coalesce into one continuous incident.
    for (uint64_t f = 47; f < 80; f++) {
        push_frame(&ring, f, 16, 16, 12);
        assert(vk_rec_on_finalize(&ring, f, &inc) == 0);
    }
    push_frame(&ring, 80, 25, 22, 16);
    vk_rec_slot(&ring, 80)->gpu_busy_ns = 16800000ull;
    assert(vk_rec_on_finalize(&ring, 80, &inc) == 0);
    for (uint64_t f = 81; f <= 83; f++) {
        push_frame(&ring, f, 16, 16, 12);
        assert(vk_rec_on_finalize(&ring, f, &inc) == 0);
    }
    push_frame(&ring, 84, 41, 40, 12);
    vk_rec_slot(&ring, 84)->bc_ns = 22000000ull;
    assert(vk_rec_on_finalize(&ring, 84, &inc) == 0);
    emitted = 0;
    for (uint64_t f = 85; f <= 90; f++) {
        push_frame(&ring, f, 16, 16, 12);
        emitted = vk_rec_on_finalize(&ring, f, &inc);
    }
    assert(emitted == 1);
    assert(inc.incident_id == 2);
    assert(inc.drop_count == 2);
    assert(inc.primary_cat == VK_RC_TEX_BC); // worse drop (41 ms) picks primary category
    assert(inc.frames[0].frame == 68);
    assert(inc.frames[inc.count - 1].frame == 90);

    // 4. Ring wraparound past 256 frames works cleanly and classifies CSF tail & thermal drops.
    for (uint64_t f = 91; f < 340; f++) {
        push_frame(&ring, f, 16, 16, 11);
        assert(vk_rec_on_finalize(&ring, f, &inc) == 0);
    }
    push_frame(&ring, 340, 25, 20, 12);
    vk_rec_slot(&ring, 340)->sub_to_gpu_end_ns = 15800000ll;
    assert(vk_rec_on_finalize(&ring, 340, &inc) == 0);
    emitted = 0;
    for (uint64_t f = 341; f <= 346; f++) {
        push_frame(&ring, f, 16, 16, 11);
        emitted = vk_rec_on_finalize(&ring, f, &inc);
    }
    assert(emitted == 1);
    assert(inc.primary_cat == VK_RC_GPU_CSF_TAIL);
    assert(inc.frames[0].frame == 328);
    assert(inc.frames[inc.count - 1].frame == 346);

    printf("test_rec_core: OK (frames=%llu drops=%llu)\n",
           (unsigned long long)ring.total_frames, (unsigned long long)ring.dropped_frames);
    return 0;
}
'''


class MaliPhase4Tests(unittest.TestCase):
    def test_phase4_settings_registered(self):
        settings = (ROOT / "nxnative/dm/settings.tsv").read_text(encoding="utf-8")
        for key in (
            "DM_VK_RECORDER\t",
            "DM_ADPF_TARGET_PCT\t",
            "DM_ADPF_GPU_HEADROOM_PCT\t",
            "DM_VK_BC_GPU\t",
            "DM_VK_SH_WARM\t",
        ):
            self.assertIn(key, settings)

    def test_bc_dec_comp_bc7_tables_match_bcdec(self):
        import re
        bcdec = (ROOT / "nxnative/dm/third_party/bcdec/bcdec.h").read_text(encoding="utf-8")
        m = re.search(r'static unsigned char partition_sets\[2\]\[64\]\[4\]\[4\]\s*=\s*\{(.*?)\n    \};', bcdec, re.S)
        self.assertIsNotNone(m)
        nums = [int(x) for x in re.findall(r'\b\d+\b', re.sub(r'/\*.*?\*/', '', m.group(1)))]
        self.assertEqual(len(nums), 2 * 64 * 16)

        def pack_table(offset):
            parts, anchors = [], []
            for p in range(64):
                vals = nums[offset + p * 16 : offset + (p + 1) * 16]
                bits = 0
                a1, a2 = 0, 0
                for idx, v in enumerate(vals):
                    sub = v & 3
                    bits |= sub << (idx * 2)
                    if v & 128:
                        if sub == 1:
                            a1 = idx
                        elif sub == 2:
                            a2 = idx
                parts.append(bits)
                anchors.append(a1 | (a2 << 8))
            return parts, anchors

        p2, a2 = pack_table(0)
        p3, a3 = pack_table(64 * 16)
        glsl = (ROOT / "nxnative/dm/android/shaders/bc_dec.comp").read_text(encoding="utf-8")

        for name, expected in (("BC7_P2", p2), ("BC7_A2", a2), ("BC7_P3", p3), ("BC7_A3", a3)):
            gm = re.search(rf'const uint {name}\[64\]\s*=\s*uint\[64\]\((.*?)\);', glsl, re.S)
            self.assertIsNotNone(gm, f"missing {name} in bc_dec.comp")
            got = [int(x, 16) for x in re.findall(r'0x([0-9a-fA-F]+)u', gm.group(1))]
            self.assertEqual(got, expected, f"{name} mismatch vs bcdec.h")

    @unittest.skipUnless(shutil.which("cc"), "a host C compiler is required")
    def test_recorder_core_ring_and_classifier(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "test_rec.c"
            exe = Path(td) / "test_rec"
            src.write_text(RECORDER_TEST_SRC, encoding="utf-8")
            subprocess.check_call([
                "cc", "-std=c11", "-O2", "-Wall", "-Wextra",
                f"-I{ROOT / 'nxnative/dm/android'}",
                str(src), "-o", str(exe),
            ])
            subprocess.check_call([str(exe)])


if __name__ == "__main__":
    unittest.main()
