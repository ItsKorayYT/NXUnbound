# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Regression tests for Mali Phase 3 loading, adaptive early-kick, BC decode, and display pacing."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import host_cc  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

EARLY_KICK_TEST_SRC = r'''
#include <assert.h>
#include <stdio.h>
#include "vk_early_kick.h"

int main(void) {
    vk_early_kick_t ek;
    memset(&ek, 0, sizeof ek);

    // 1. Default on non-Mali is OFF; on Mali is AUTO.
    vk_ek_parse(&ek, NULL, 0);
    assert(ek.mode == VK_EK_OFF);
    vk_ek_parse(&ek, NULL, 1);
    assert(ek.mode == VK_EK_AUTO);

    // 2. Explicit 0 disables on Mali.
    vk_ek_parse(&ek, "0", 1);
    assert(ek.mode == VK_EK_OFF);
    vk_ek_begin_sub(&ek, 1000000ull, 0);
    assert(vk_ek_should_split(&ek, 10, 200, 3000000ull, 0) == 0);

    // 3. Explicit fixed N > 0 kicks strictly at pass N.
    vk_ek_parse(&ek, "6", 1);
    assert(ek.mode == VK_EK_FIXED && ek.fixed_pass == 6);
    vk_ek_begin_sub(&ek, 1000000ull, 0);
    assert(vk_ek_should_split(&ek, 5, 200, 3000000ull, 0) == 0);
    assert(vk_ek_should_split(&ek, 6, 1, 1000001ull, 0) == 1);
    vk_ek_note_kicked(&ek, 6);
    assert(vk_ek_should_split(&ek, 7, 500, 5000000ull, 0) == 0); // once per submission

    // 4. Adaptive mode: tiny 2D / loading scenes never split.
    memset(&ek, 0, sizeof ek);
    vk_ek_parse(&ek, "auto", 1);
    for (int f = 0; f < 20; f++) {
        vk_ek_begin_sub(&ek, 0, 0);
        vk_ek_end_sub(&ek, 8, 40, 600000ull);
    }
    vk_ek_begin_sub(&ek, 0, 0);
    assert(vk_ek_should_split(&ek, 6, 30, 500000ull, 0) == 0);

    // 5. Adaptive mode: tiny secondary submission (1 pass, 2 draws) must not corrupt main EMA.
    memset(&ek, 0, sizeof ek);
    vk_ek_parse(&ek, "auto", 1);
    for (int f = 0; f < 10; f++) {
        vk_ek_begin_sub(&ek, 0, 0);
        vk_ek_end_sub(&ek, 32, 400, 3200000ull);
        vk_ek_begin_sub(&ek, 0, 0);
        vk_ek_end_sub(&ek, 1, 2, 100000ull); // secondary helper CB
    }
    assert((ek.ema_passes >> 8) == 32);
    assert((ek.ema_draws >> 8) == 400);

    // 6. Adaptive mode: GPU-heavy 37-pass scene uses pipelined multi-chunk kicks (2-3 splits),
    //    keeps cur_pass bounded <= 6 for low tail latency, and widens chunk_passes (never shrinks below 8).
    memset(&ek, 0, sizeof ek);
    vk_ek_parse(&ek, "auto", 1);
    int last_splits = 0;
    for (int f = 0; f < 30; f++) {
        vk_ek_begin_sub(&ek, 0, 0);
        int cb_d = 0, splits = 0;
        for (int p = 1; p <= 37; p++) {
            cb_d += 8;
            if (vk_ek_should_split(&ek, p, cb_d, (uint64_t)p * 50000ull, 0)) {
                vk_ek_note_kicked(&ek, p);
                cb_d = 0;
                splits++;
            }
        }
        last_splits = splits;
        vk_ek_end_sub(&ek, 37, 296, 1800000ull);
        if (splits > 0) vk_ek_post_feedback(&ek, 500000ull, 3500000ull, 13000000ull);
    }
    assert(last_splits >= 2 && last_splits <= 3);
    assert(ek.cur_pass == 6); // bounded early kick (4..6)
    assert(ek.chunk_passes > 8 && ek.chunk_passes <= 12); // bubbles widen chunks, never shrink below 8
    assert(ek.max_splits == 3);

    // 7. GPU-light multi-pass scene (< 4 ms GPU busy) drops max_splits to 1 to save submit overhead.
    for (int f = 0; f < 24; f++) {
        vk_ek_begin_sub(&ek, 0, 0);
        vk_ek_end_sub(&ek, 24, 200, 1200000ull);
        vk_ek_post_feedback(&ek, 1000000ull, 500000ull, 2000000ull);
    }
    vk_ek_begin_sub(&ek, 0, 0);
    assert(ek.max_splits == 1);

    // 8. Healthy GPU-heavy stage (low bubble 200 us, ample Part 0 GPU 5 ms) restores max_splits=3 and pulls cur_pass earlier.
    int start_pass = ek.cur_pass;
    for (int f = 0; f < 40; f++) {
        vk_ek_begin_sub(&ek, 0, 0);
        vk_ek_end_sub(&ek, 40, 420, 3200000ull);
        vk_ek_post_feedback(&ek, 5000000ull, 200000ull, 12000000ull);
    }
    vk_ek_begin_sub(&ek, 0, 0);
    assert(ek.max_splits == 3);
    assert(ek.cur_pass < start_pass && ek.cur_pass >= 4);

    // 9. Respects cb_draws_limit != 0 (never double-splits when DM_VK_CB_DRAWS is active).
    assert(vk_ek_should_split(&ek, 12, 200, 2000000ull, 128) == 0);

    return 0;
}
'''

BC_SLICE_TEST_SRC = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "nvn_bc.h"

static uint32_t xorshift32(uint32_t *s) {
    uint32_t x = *s;
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    return *s = x;
}

int main(void) {
    const int fmts[] = {0x41, 0x42, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48,
                        0x49, 0x4a, 0x4b, 0x4c, 0x4d, 0x4e, 0x4f, 0x50};
    const unsigned dims[][3] = {
        {1, 1, 1}, {3, 5, 1}, {13, 11, 1}, {16, 16, 1}, {17, 13, 3}, {32, 20, 2}
    };
    uint32_t rng = 0x12345678u;

    for (size_t fi = 0; fi < sizeof(fmts) / sizeof(fmts[0]); fi++) {
        int f = fmts[fi];
        unsigned pix = nvn_bc_pixel_size(f);
        unsigned blk = nvn_bc_block_size(f);
        assert(pix > 0 && blk > 0);
        for (size_t di = 0; di < sizeof(dims) / sizeof(dims[0]); di++) {
            unsigned w = dims[di][0], h = dims[di][1], d = dims[di][2];
            unsigned nx = (w + 3) / 4, ny = (h + 3) / 4;
            size_t srow = (size_t)nx * blk;
            size_t sslice = srow * ny;
            size_t drow = (size_t)w * pix;
            size_t dslice = drow * h;

            uint8_t *src = malloc(sslice * d);
            uint8_t *ref = calloc(dslice * d, 1);
            uint8_t *got = calloc(dslice * d, 1);
            assert(src && ref && got);
            for (size_t i = 0; i < sslice * d; i++) src[i] = (uint8_t)(xorshift32(&rng) & 0xff);

            assert(nvn_bc_decode(f, w, h, d, src, sslice * d, srow, sslice,
                                 ref, dslice * d, drow, dslice) == 0);

            // Decode strip-by-strip (1 block row at a time into a cached strip, matching gfx_vk_tex.c)
            uint8_t *strip = malloc(4 * drow);
            assert(strip);
            for (unsigned z = 0; z < d; z++) {
                const uint8_t *sp = src + z * sslice;
                uint8_t *dp = got + z * dslice;
                for (unsigned by = 0; by < ny; by++) {
                    unsigned py0 = by * 4;
                    unsigned py1 = py0 + 4;
                    if (py1 > h) py1 = h;
                    unsigned ph = py1 - py0;
                    nvn_bc_decode_slice_rows(f, w, ph, sp + (size_t)by * srow, srow, strip, drow, 0, 1);
                    memcpy(dp + (size_t)py0 * drow, strip, (size_t)ph * drow);
                }
            }
            assert(memcmp(ref, got, dslice * d) == 0);
            free(strip); free(src); free(ref); free(got);
        }
    }
    return 0;
}
'''


def snap_period_to_refresh(want_ns: int, refresh_ns: int) -> int:
    if not want_ns or not refresh_ns:
        return want_ns
    k = (want_ns + refresh_ns // 2) // refresh_ns
    if not k:
        return want_ns
    snapped = k * refresh_ns
    diff = abs(snapped - want_ns)
    return snapped if diff * 100 <= want_ns else want_ns


class MaliPhase3Tests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('cc'), 'a host C compiler is required')
    def test_adaptive_early_kick(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'test_ek.c').write_text(EARLY_KICK_TEST_SRC, encoding='utf-8')
            subprocess.run(
                ['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                 '-I' + str(ROOT / 'nxnative/dm/android'),
                 str(p / 'test_ek.c'), '-o', str(p / 'test_ek')],
                check=True,
            )
            subprocess.run([str(p / 'test_ek')], check=True)

    @unittest.skipUnless(shutil.which('cc'), 'a host C compiler is required')
    def test_bc_decode_slice_rows_exact(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'test_bc.c').write_text(BC_SLICE_TEST_SRC, encoding='utf-8')
            subprocess.run(
                ['cc', '-std=c11', '-O2', '-Wall', '-Wextra',
                 '-I' + str(ROOT / 'nxnative/dm/gfx/tex'),
                 str(p / 'test_bc.c'),
                 str(ROOT / 'nxnative/dm/gfx/tex/nvn_bc.c'),
                 '-o', str(p / 'test_bc')],
                check=True,
            )
            subprocess.run([str(p / 'test_bc')], check=True)

    def test_refresh_period_snap_math(self):
        # 120.192 Hz panel (8.320 ms refresh): 60/30/40 fps snap cleanly to 2/4/3 refreshes.
        self.assertEqual(snap_period_to_refresh(16666667, 8320000), 16640000)
        self.assertEqual(snap_period_to_refresh(33333333, 8320000), 33280000)
        self.assertEqual(snap_period_to_refresh(25000000, 8320000), 24960000)
        # Exact 60 Hz panel: stays 16.666667 ms.
        self.assertEqual(snap_period_to_refresh(16666667, 16666667), 16666667)
        # 90 Hz panel (11.111 ms): 60 fps (16.667 ms) is not within 1% of 1x or 2x refresh -> unchanged.
        self.assertEqual(snap_period_to_refresh(16666667, 11111111), 16666667)
        # Zero refresh -> unchanged.
        self.assertEqual(snap_period_to_refresh(16666667, 0), 16666667)

    def test_phase3_settings_and_concurrency_invariants(self):
        settings = (ROOT / 'nxnative/dm/settings.tsv').read_text(encoding='utf-8')
        for key in ('DM_LOAD_PROF\t', 'DM_VK_DROP_LOG\t', 'DM_VK_EARLY_KICK\tstr\tauto\t'):
            self.assertIn(key, settings, f'Missing expected settings.tsv entry: {key}')
        workers = (ROOT / 'nxnative/dm/android/gfx_vk_workers.c').read_text(encoding='utf-8')
        self.assertIn('memory_order_seq_cst', workers)
        self.assertGreaterEqual(workers.count('memory_order_seq_cst'), 4)
        present = (ROOT / 'nxnative/dm/android/gfx_vk_present.c').read_text(encoding='utf-8')
        self.assertIn('int mtl_link_wait_vsync(', present)
        self.assertIn('uint64_t dm_display_period_ns(', present)


if __name__ == '__main__':
    unittest.main()
