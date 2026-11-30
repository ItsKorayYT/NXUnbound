# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Validate the production clip-depth transform on vertex and geometry SPIR-V."""

import ctypes
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "nxnative/dm/android/gfx_vk_depth_clip.c"


def native_library(directory):
    compiler = os.environ.get("MALI_TEST_CC") or shutil.which("clang" if os.name == "nt" else "cc")
    if not compiler:
        raise unittest.SkipTest("set MALI_TEST_CC to the NDK clang on Windows")
    if os.name != "nt":
        library = directory / "depth.so"
        subprocess.run([compiler, "-shared", "-fPIC", "-O2", SOURCE, "-o", library], check=True)
        return library
    # The transformer uses only four C library functions. Link the Windows SDK's UCRT
    # import library, so the optional Visual Studio C headers and startup objects are unnecessary.
    sdk = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/Lib"
    libs = sorted(sdk.glob("*/ucrt/x64/ucrt.lib"))
    if not libs:
        raise unittest.SkipTest("Windows SDK UCRT import library unavailable")
    (directory / "stdlib.h").write_text("void *malloc(__SIZE_TYPE__); void *calloc(__SIZE_TYPE__, __SIZE_TYPE__); void free(void *);\n#define NULL ((void *)0)\n")
    (directory / "string.h").write_text("void *memcpy(void *, const void *, __SIZE_TYPE__);\n")
    obj, library = directory / "depth.obj", directory / "depth.dll"
    copy_source, copy_obj = directory / "copy.c", directory / "copy.obj"
    copy_source.write_text("""
void *memcpy(void *out, const void *in, __SIZE_TYPE__ count) {
    volatile unsigned char *dst = out;
    const unsigned char *src = in;
    for (__SIZE_TYPE__ i = 0; i < count; i++) dst[i] = src[i];
    return out;
}
""")
    linker = Path(shutil.which(compiler) or compiler).with_name("ld.lld.exe")
    subprocess.run([compiler, "--target=x86_64-pc-windows-msvc", "-ffreestanding", "-O2", "-I", directory,
                    "-c", SOURCE, "-o", obj], check=True)
    subprocess.run([compiler, "--target=x86_64-pc-windows-msvc", "-ffreestanding", "-O2",
                    "-c", copy_source, "-o", copy_obj], check=True)
    subprocess.run([linker, "-flavor", "link", "/dll", "/noentry", "/nodefaultlib", "/export:spv_depth_clip",
                    f"/out:{library}", obj, copy_obj, libs[-1]], check=True)
    return library


def instructions(code):
    words = struct.unpack(f"<{len(code) // 4}I", code)
    at = 5
    while at < len(words):
        count = words[at] >> 16
        yield words[at] & 0xffff, words[at + 1:at + count]
        at += count


@unittest.skipUnless(shutil.which("glslc") and shutil.which("spirv-val"), "NDK shader tools unavailable")
class DepthClip(unittest.TestCase):
    def test_final_vertex_return_and_each_geometry_emission_are_remapped(self):
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            lib = ctypes.CDLL(str(native_library(directory)))
            try:
                transform = lib.spv_depth_clip
                uint = ctypes.c_uint32
                transform.argtypes = [ctypes.c_char_p, uint, ctypes.c_int, ctypes.POINTER(uint)]
                transform.restype = ctypes.c_void_p
                crt = ctypes.CDLL("ucrtbase.dll") if os.name == "nt" else ctypes.CDLL(None)
                crt.free.argtypes = [ctypes.c_void_p]
                fixtures = (
                    (0, "vert", "void main(){gl_Position=vec4(0,0,-1,1);}", 253, 1),
                    (2, "geom", "layout(points) in; layout(points,max_vertices=2) out;"
                     "vec4 point(){return gl_in[0].gl_Position;}"
                     "void main(){gl_Position=point();EmitVertex();gl_Position=point()*2;EmitVertex();EndPrimitive();}", 218, 2),
                )
                for stage, suffix, source, opcode, expected in fixtures:
                    with self.subTest(stage=suffix):
                        raw = subprocess.check_output(["glslc", "--target-env=vulkan1.1", f"-fshader-stage={suffix}", "-o", "-", "-"],
                                                      input=("#version 450\n" + source).encode())
                        words = uint()
                        pointer = transform(raw, len(raw) // 4, stage, ctypes.byref(words))
                        self.assertTrue(pointer)
                        try:
                            fixed = ctypes.string_at(pointer, words.value * 4)
                        finally:
                            crt.free(pointer)
                        subprocess.run(["spirv-val", "--target-env", "vulkan1.1", "-"], input=fixed, check=True)
                        ops = list(instructions(fixed))
                        sites = [i for i, (op, _) in enumerate(ops) if op == opcode]
                        self.assertEqual(len(sites), expected)
                        for i in sites:
                            self.assertEqual([op for op, _ in ops[i - 8:i]], [61, 81, 81, 133, 133, 129, 82, 62])
                            self.assertEqual((ops[i - 7][1][-1], ops[i - 6][1][-1], ops[i - 2][1][-1]), (2, 3, 2))
                        self.assertFalse(transform(raw, len(raw) // 4, 1, ctypes.byref(words)))
            finally:
                if os.name == "nt":
                    # A loaded DLL cannot be deleted when TemporaryDirectory exits.
                    import _ctypes
                    _ctypes.FreeLibrary(lib._handle)
