# NXUnbound Architecture Summary

This document provides a high-level overview of how **NXUnbound** turns a user-supplied Switch dump into a native Android APK and executes it with low overhead on stock ARM Mali, Adreno, and Xclipse Vulkan drivers. For deep implementation invariants, see [ARCHITECTURE.md](ARCHITECTURE.md) and [MALI_DEVELOPMENT.md](MALI_DEVELOPMENT.md).

---

## End-to-End Flow

```mermaid
flowchart LR
    A["User Game Dump<br/>(NSP / XCI / NSZ / XCZ)<br/>+ prod.keys"] --> B["Desktop App (gui/)<br/>or CLI (porter/)"]
    B --> C["Extract & Verify<br/>(nx_extract + RomFS)"]
    C --> D["ARM64 Static Rewriter<br/>(NSO Patching)"]
    C --> E["Shader Translation<br/>(NVN -> SPIR-V -> zstd dmsv)"]
    D --> F["Android Host Build<br/>(NDK r27c -> libdmhost.so)"]
    E --> F
    F --> G["Native APK + Data Pack<br/>(mkapk.py + APK Sign v2)"]
    G --> H["Android Device (ARM64)<br/>Native Execution + Vulkan 1.3"]
```

---

## Repository Layers

| Layer | Directory | Responsibility |
|---|---|---|
| **Desktop UI** | `gui/` | PySide6 dark-first desktop application (`app.py`, `theme.py`, `runner.py`). Drives `python -m porter` via JSON progress streams; contains zero pipeline logic. |
| **Port Pipeline & CLI** | `porter/` | Headless build orchestrator (`doctor`, `inspect`, `profiles`, `port`, `install`, `saves`, `driver`, `host`, `tools`). |
| **Shared Horizon Host & Translator** | `nxnative/dm/{host,gfx,tools}` | Switch OS HLE services (FS, HID, audio, threading, NVN front-end), ARM64 rewriter, and Ryujinx-based shader translator (`dmsh_xlate`). |
| **Android Runtime & Mali Vulkan Backend** | `nxnative/dm/android/` | NativeActivity front end, lightweight overlay/pause menu (`gfx_vk_present.c`), Vulkan 1.3 NVN replay engine (`gfx_vk_*`), compute BC decoder (`bc_dec.comp`), worker pool, ADPF scheduler, and flight recorder (`vk_perf_recorder.c`). |
| **Game Profiles** | `nxnative/dm/games/<title ID>/` | Data-only per-game definitions (`game.tsv`, `android.tsv`, shader maps, optional `patches.py`). Core code never branches on Title IDs. |
| **Packaging & Distribution** | `packaging/` | PyInstaller desktop bundles, Linux AppImages, Windows custom bootloader builder, and automated GPLv3 Corresponding Source archives. |

---

## Mali Vulkan Execution Architecture (Phases 1–4)

On non-BCn GPUs such as stock ARM Mali (`0x13b5`), NXUnbound activates capability-gated subsystems without regressing Adreno/Xclipse paths:

1. **Coherency & Command Memory (`nvn_dirty.c`, `gfx_vk_core.c`)**
   - Demand-paged CPU-cached host shadow for NVN command memory + write-combined AHardwareBuffer pools (`DM_NVN_HOST_CMD=1`, `DM_VK_MALI_WC_POOL=1`), O(1) untouched-pool skipping, coalesced `mprotect`, and single batched `dsb ish` cache maintenance.
2. **GPU Compute BC Texture Decoding (`shaders/bc_dec.comp`, `gfx_vk_bc_gpu.c`)**
   - Bit-exact GLSL 450 compute decoding for BC1–BC5 and BC7 directly into device-local AFBC-optimal images (`4–8×` less host staging bandwidth, `74.4×` less CPU decode time), with automatic CPU fallback for tiny mips (`<256 px`) and BC6H.
3. **Tile-Friendly Pass & Barrier Pipeline (`vk_early_kick.h`, `gfx_vk_exec*.inc`)**
   - Eliminates mid-pass tile flushes (`DM_VK_CB_DRAWS=0`), coalesces redundant barriers, uses `VK_KHR_load_store_op_none` on read-only depth passes, retains safe same-RT UI passes (`DM_VK_ORDER_KEEP=3`), and submits bounded pipelined early GPU chunks (`DM_VK_EARLY_KICK=auto`) at clean render-pass boundaries to hide Mali CSF launch latency.
4. **Decoupled Presentation & Pacing (`gfx_vk_present.c`, `perf_android.c`)**
   - Dedicated Vulkan present queue (`V.q_present`) synchronized via timeline semaphores, display-refresh-locked pacing (`vk_snap_period_to_refresh`), median-of-5 GPU duration estimation, single-pass present + direct pre-rotation + overlay, and thermally-guarded ADPF CPU/GPU headroom hints.
5. **Opt-In Observability (`gfx_vk_prof.c`, `vk_perf_recorder.c`)**
   - Zero-cost when off; when enabled (`DM_VK_RECORDER=1`), captures a 256-frame RAM ring buffer and dumps drop-window forensics on a background writer thread with zero critical-path I/O.
