# Yoshi's Crafted World (`01006000040C2000`)

Update 1.0.1 (`v65536`), Unreal Engine 4.18 (`PJ033-Switch.pak`), SDK 4.4.1 (23,557 shaders, all translated).

## Status

Playable on Android — verified on Xiaomi 2602EPTC0G (MediaTek Dimensity 9500, ARM Mali-G1-Ultra MC12, stock Vulkan 54.1.0, Android 16) at locked 60 fps (`p99 16.64 ms`, 0 dropped frames, 0 `[RED]` lines, clean audio, ~3.84 GB steady-state PSS).

## What it needs

- Heap memory layout (`mem_reserve 0x100000000`, `mem_alias 0x10000000`, `app_pool 0xCD500000`, `sys_resource 0x0`, `mem_used 0x70e4000`) in [`game.tsv`](game.tsv).
- `tex_flush_upload on` and `tex_dirty_upload on` in [`game.tsv`](game.tsv): UE4's texture streamer writes cooked mip levels into `CPU_UNCACHED` pools without flushing; without both keys the 3D scene renders black (`packaged textures: first uploads 0`).
- `android_fetch1d buffer` in [`game.tsv`](game.tsv): UE4 shaders read skinning and buffer tables through 1D integer fetches (`Buffer<float4>`) bound as Vulkan texture buffers.
- Default `19.2 MHz` GPU tick rate (no `gpu_tick_rate 614.4` override): keeping UE4's dynamic resolution scaler inactive preserves full native docked resolution (`1584×892` / `1920×1080`) while holding locked 60 fps on Dimensity 9500.
- `env DM_ADAPTIVE_FPS=0` in [`android.tsv`](android.tsv): prevents early boot loading hitches from stepping the adaptive governor down to 30/40 fps.
- Core fixes verified with this title:
  - GPU-copied mip preservation (`gpu_levels`) in `gfx_vk_tex.c` / `gfx_vk_exec_copies.inc` and `int_inputs()` fix in `shader_vk.py`.
  - Ryujinx `BranchElimination` SSA/PHI preservation for UE4 Bokeh DOF shaders (`BranchElimination.cs`, `Optimizer.cs`).
  - General FP16 render-target output clamping to `[-65504, 65504]` (`gfx_vk_fp16_clamp.c`) preventing `RGBA16F` `+Inf` overflow on sky depth.
  - Multi-release audio event re-signaling in `hle_audio.c` (`h_au_Released`) preventing UE4 `FMixerPlatformSwitch` double-buffer lockup.
  - Mali GPU compute BC decode + coalesced barriers in `copy_b2t`, finalized-texture eviction + `imgblk`/`zcf`/`vk_scratch` reclamation, and Mali `zc_fill` cache clean + lazy non-buffer pools in `gfx_vk_core.c`.
