# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Check the production divisor selection against Vulkan's attribute index rule."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


DRAW = Path(__file__).resolve().parents[1] / "nxnative/dm/android/gfx_vk_exec_draws.inc"
HARNESS = """
int main(void) {
    for (uint32_t divisor = 0; divisor <= 32; divisor++) {
        for (uint32_t base = 0; base <= 16; base++) {
            for (uint32_t count = 1; count <= 16; count++) {
                if (draw_vertex_divisor(divisor, 1, base, count) != divisor) return 1;
                uint32_t effective = draw_vertex_divisor(divisor, 0, base, count);
                if (divisor > 1 && base && count == 1) {
                    if (effective != 1) return 2;
                } else if (effective != divisor) return 3;
                if (!divisor) continue;
                for (uint32_t i = 0; i < count; i++) {
                    if (base + i / divisor != base + i / effective) return 4;
                }
            }
        }
    }
    return 0;
}
"""


class FirstInstance(unittest.TestCase):
    def test_single_instance_keeps_the_attribute_index_and_other_draws_keep_their_divisor(self):
        compiler = os.environ.get("MALI_TEST_CC") or shutil.which("clang" if os.name == "nt" else "cc")
        if not compiler:
            self.skipTest("set MALI_TEST_CC to the NDK clang on Windows")
        source = DRAW.read_text(encoding="utf-8")
        begin = source.index("static uint32_t draw_vertex_divisor(")
        end = source.index("\n}", begin) + 2
        with tempfile.TemporaryDirectory() as scratch:
            path = Path(scratch)
            c_file = path / "check.c"
            executable = path / "check.exe"
            c_file.write_text("typedef unsigned int uint32_t;\n" + source[begin:end] + HARNESS, encoding="utf-8")
            if os.name == "nt":
                # The NDK's ld.lld can link PE without the optional Visual Studio C runtime.
                obj = path / "check.obj"
                linker = Path(shutil.which(compiler) or compiler).with_name("ld.lld.exe")
                subprocess.run([compiler, "--target=x86_64-pc-windows-msvc", "-fno-stack-protector",
                                "-O2", "-c", str(c_file), "-o", str(obj)], check=True)
                subprocess.run([str(linker), "-flavor", "link", "/entry:main", "/subsystem:console",
                                "/nodefaultlib", f"/out:{executable}", str(obj)], check=True)
            else:
                subprocess.run([compiler, "-O2", str(c_file), "-o", str(executable)], check=True)
            subprocess.run([str(executable)], check=True)
