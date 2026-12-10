# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Validate the production FP16 render-target output clamp on fragment SPIR-V."""

import ctypes
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[1] / "nxnative/dm/android/gfx_vk_fp16_clamp.c"


def find_shader_tool(name):
    found = shutil.which(name)
    if found:
        return found
    ndk = os.environ.get("ANDROID_NDK_HOME")
    if ndk:
        host = "windows-x86_64" if os.name == "nt" else "linux-x86_64"
        ext = ".exe" if os.name == "nt" else ""
        cand = Path(ndk) / "shader-tools" / host / (name + ext)
        if cand.exists():
            return str(cand)
    return None


def native_library(directory):
    compiler = os.environ.get("MALI_TEST_CC") or shutil.which("clang" if os.name == "nt" else "cc")
    if not compiler:
        raise unittest.SkipTest("set MALI_TEST_CC to the NDK clang on Windows")
    if os.name != "nt":
        library = directory / "fp16_clamp.so"
        subprocess.run([compiler, "-shared", "-fPIC", "-O2", SOURCE, "-o", library], check=True)
        return library
    sdk = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/Lib"
    libs = sorted(sdk.glob("*/ucrt/x64/ucrt.lib"))
    if not libs:
        raise unittest.SkipTest("Windows SDK UCRT import library unavailable")
    (directory / "stdlib.h").write_text(
        "void *malloc(__SIZE_TYPE__); void *calloc(__SIZE_TYPE__, __SIZE_TYPE__); void free(void *);\n"
        "#define NULL ((void *)0)\n"
    )
    (directory / "string.h").write_text("void *memcpy(void *, const void *, __SIZE_TYPE__);\n")
    obj, library = directory / "fp16.obj", directory / "fp16.dll"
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
    subprocess.run([linker, "-flavor", "link", "/dll", "/noentry", "/nodefaultlib", "/export:spv_fp16_clamp",
                    f"/out:{library}", obj, copy_obj, libs[-1]], check=True)
    return library


def instructions(code):
    words = struct.unpack(f"<{len(code) // 4}I", code)
    at = 5
    while at < len(words):
        count = words[at] >> 16
        yield words[at] & 0xffff, words[at + 1:at + count]
        at += count


def run_clamp(transform, crt, raw, loc_mask):
    uint = ctypes.c_uint32
    words = uint()
    ptr = transform(raw, len(raw) // 4, loc_mask, ctypes.byref(words))
    if not ptr:
        return None
    try:
        return ctypes.string_at(ptr, words.value * 4)
    finally:
        crt.free(ptr)


def validate_spv(spirv_val, code, scratch):
    p = scratch / "check.spv"
    p.write_bytes(code)
    subprocess.run([spirv_val, "--target-env", "vulkan1.1", str(p)], check=True)


class Fp16ClampTests(unittest.TestCase):
    def test_vector_and_component_stores_mrt_and_non_float(self):
        glslc = find_shader_tool("glslc")
        spirv_as = find_shader_tool("spirv-as")
        spirv_val = find_shader_tool("spirv-val")
        if not (glslc and spirv_as and spirv_val):
            raise unittest.SkipTest("NDK shader tools unavailable")
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            lib = ctypes.CDLL(str(native_library(directory)))
            try:
                transform = lib.spv_fp16_clamp
                uint = ctypes.c_uint32
                transform.argtypes = [ctypes.c_char_p, uint, uint, ctypes.POINTER(uint)]
                transform.restype = ctypes.c_void_p
                crt = ctypes.CDLL("ucrtbase.dll") if os.name == "nt" else ctypes.CDLL(None)
                crt.free.argtypes = [ctypes.c_void_p]

                # 1. Direct vec4 MRT fragment shader: clamp only location 0, then only location 1, then both.
                mrt_glsl = (
                    "#version 450\n"
                    "layout(location = 0) in vec4 v;\n"
                    "layout(location = 0) out vec4 out0;\n"
                    "layout(location = 1) out vec4 out1;\n"
                    "layout(location = 2) out uvec4 out2;\n"
                    "void main() { out0 = v; out1 = v * 2.0; out2 = uvec4(1u); }\n"
                )
                src_p = directory / "mrt.frag"
                spv_p = directory / "mrt.spv"
                src_p.write_text(mrt_glsl, encoding="utf-8")
                subprocess.run([glslc, "--target-env=vulkan1.1", "-fshader-stage=frag", str(src_p), "-o", str(spv_p)], check=True)
                mrt_raw = spv_p.read_bytes()

                for mask, expected_clamps in ((0b001, 1), (0b010, 1), (0b011, 2)):
                    with self.subTest(mrt_mask=bin(mask)):
                        fixed = run_clamp(transform, crt, mrt_raw, mask)
                        self.assertIsNotNone(fixed)
                        validate_spv(spirv_val, fixed, directory)
                        ops = list(instructions(fixed))
                        stores = [i for i, (op, _) in enumerate(ops) if op == 62]
                        clamped = [i for i in stores if i >= 4 and [op for op, _ in ops[i - 4:i]] == [186, 169, 184, 169]]
                        self.assertEqual(len(clamped), expected_clamps)
                        consts = {args[2] for op, args in ops if op == 43 and len(args) == 3}
                        self.assertIn(0x477fe000, consts)
                        self.assertIn(0xc77fe000, consts)

                # Non-float location 2 (uvec4) and zero mask must not rewrite.
                self.assertIsNone(run_clamp(transform, crt, mrt_raw, 0b100))
                self.assertIsNone(run_clamp(transform, crt, mrt_raw, 0))

                # 2. Component AccessChain stores (Ryujinx translator pattern) WITHOUT GLSL.std.450 or OpTypeBool.
                comp_asm = """
               OpCapability Shader
               OpMemoryModel Logical GLSL450
               OpEntryPoint Fragment %main "main" %in0 %out0
               OpExecutionMode %main OriginUpperLeft
               OpDecorate %in0 Location 0
               OpDecorate %out0 Location 0
       %void = OpTypeVoid
         %ft = OpTypeFunction %void
      %float = OpTypeFloat 32
    %v4float = OpTypeVector %float 4
        %int = OpTypeInt 32 1
      %int_0 = OpConstant %int 0
      %int_3 = OpConstant %int 3
   %p_in_v4  = OpTypePointer Input %v4float
  %p_out_v4  = OpTypePointer Output %v4float
  %p_out_f   = OpTypePointer Output %float
        %in0 = OpVariable %p_in_v4 Input
       %out0 = OpVariable %p_out_v4 Output
       %main = OpFunction %void None %ft
      %entry = OpLabel
        %val = OpLoad %v4float %in0
         %x  = OpCompositeExtract %float %val 0
         %w  = OpCompositeExtract %float %val 3
         %px = OpAccessChain %p_out_f %out0 %int_0
               OpStore %px %x
         %pw = OpAccessChain %p_out_f %out0 %int_3
               OpStore %pw %w
               OpReturn
               OpFunctionEnd
"""
                asm_p = directory / "comp.spvasm"
                comp_p = directory / "comp.spv"
                asm_p.write_text(comp_asm, encoding="utf-8")
                subprocess.run([spirv_as, "--target-env", "vulkan1.1", str(asm_p), "-o", str(comp_p)], check=True)
                comp_raw = comp_p.read_bytes()
                fixed_comp = run_clamp(transform, crt, comp_raw, 1)
                self.assertIsNotNone(fixed_comp)
                validate_spv(spirv_val, fixed_comp, directory)
                ops = list(instructions(fixed_comp))
                stores = [i for i, (op, _) in enumerate(ops) if op == 62]
                clamped = [i for i in stores if i >= 4 and [op for op, _ in ops[i - 4:i]] == [186, 169, 184, 169]]
                self.assertEqual(len(clamped), 2)

                # 3. Vertex shader must return NULL.
                vs_p = directory / "vs.vert"
                vs_spv = directory / "vs.spv"
                vs_p.write_text("#version 450\nlayout(location=0) out vec4 o;\nvoid main(){gl_Position=vec4(0);o=vec4(1);}\n", encoding="utf-8")
                subprocess.run([glslc, "--target-env=vulkan1.1", "-fshader-stage=vert", str(vs_p), "-o", str(vs_spv)], check=True)
                self.assertIsNone(run_clamp(transform, crt, vs_spv.read_bytes(), 1))
            finally:
                if os.name == "nt":
                    import _ctypes
                    _ctypes.FreeLibrary(lib._handle)


if __name__ == "__main__":
    unittest.main()
