# Changelog

All notable changes to **NXUnbound** are documented in this file.  
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and Semantic Versioning (`0.MINOR.PATCH` while pre-1.0).

---

## [0.5.0-rc1] — Unreleased (Release Preparation)

### Brand Identity & Product Presentation
- Established independent **NXUnbound** identity (*"Native execution. Beyond boundaries."*) with dark-first obsidian + subtle violet visual language.
- Created master SVG branding assets (`docs/brand/`), brand style guide (`docs/BRAND_GUIDE.md`), README hero banner, GitHub social preview, desktop icons (`gui/icon.png`, `packaging/nxunbound.ico`), and Android adaptive icon layers.
- Redesigned the PySide6 desktop application (`gui/app.py`, `gui/theme.py`) with a modern left sidebar shell, structured workflow cards, collapsible Advanced & Packaging options, side-by-side pipeline stages and live log view, searchable/filterable Game Library, and polished Setup & Save Manager screens.
- Polished the Android in-game pause menu, layout editor toolbar, save picker, text keyboard, menu pill icon, and FPS/frametime HUD (`nxnative/dm/android/gfx_vk_present.c`) with the NXUnbound obsidian/violet palette and a compact `REC` HUD indicator when `DM_VK_RECORDER=1` is active.
- Added comprehensive public repository documentation: revamped `README.md`, GitHub issue/PR templates, `CODE_OF_CONDUCT.md`, `docs/COMPATIBILITY_MATRIX.md`, `docs/TESTED_DEVICES.md`, `docs/ARCHITECTURE_SUMMARY.md`, and `docs/RELEASE_CHECKLIST.md`.
- Updated release packaging (`packaging/build_bundle.py`, `packaging/build_appimage.py`, `.github/workflows/release-*.yml`) for `nxunbound` release archives while preserving GPL-3.0-only Corresponding Source archives and dependency manifests.

### Mali Vulkan Engine — Phase 4 (`cdcfddb3`, tag `mali-phase4-checkpoint`)
- Added lock-free rolling real-time performance flight recorder (`DM_VK_RECORDER=1`) with background drop-context dumping (`perf_recorder.tsv` / `perf_recorder_summary.txt`, zero critical-path I/O).
- Implemented GLSL 450 Vulkan compute BC1–BC5/BC7 texture decoder (`shaders/bc_dec.comp`, `gfx_vk_bc_gpu.c`), cutting CPU BC texture decode time by **74.4×** (`775.6 ms → 10.42 ms`).
- Added median-of-5 `pace_desired()` GPU estimation, bounded pipelined early GPU kick (`[4..6]` first pass, `[8..12]` chunking), compute-to-compute narrow barriers, safe same-RT pass retention (`DM_VK_ORDER_KEEP=3`), widened `vk_image_memory` suballocation (up to 8 MB), and thermally-guarded ADPF GPU headroom (`DM_ADPF_GPU_HEADROOM_PCT=50`).
- Reduced clean 1080p docked GPU busy time from `13.95 ms` to **`10.64 ms`** (`6.03 ms` headroom under 16.67 ms, `2.2×` Phase 3) and cut real-world severe `>25 ms` stutters by `-39.0%` and `>35 ms` freezes by `-41.9%` at Thermal Status 0.

### Mali Vulkan Engine — Phase 3 (`1efd8834`, tag `mali-phase3-checkpoint`)
- Added persistent 4-worker thread pool (`gfx_vk_workers.c`) and parallel cached-strip BC decoding (`nvn_bc_decode_rows`).
- Expanded zero-copy pool reuse (`512 MB` free-list + WC slabs), single-copy `mremap` teardown, and async deferred frees (`df_wait`: `88.3 ms → 0.0 ms`).
- Moved SPIR-V rewriting and `vkCreateShaderModule` outside `g_sh_mu` (`16.6×` less lock wait) and added cache-aware parallel pipeline prewarm (`3.3×` faster graphics, `7.1–8.3×` faster compute).
- Implemented general-purpose adaptive pipelined early GPU submission (`DM_VK_EARLY_KICK=auto`) and display-refresh-locked pacing (`vk_snap_period_to_refresh`), cutting Boot-to-Frame-1 by **-38.3%** (`3.20 s → 1.98 s`).

### Mali Vulkan Engine — Phase 2 (`4c9b77bf`, tag `mali-phase2-checkpoint`)
- Delivered stock ARM Mali Vulkan 1.3 compatibility: clip-space depth remap (`-1..1 → 0..1` without `VK_EXT_depth_clip_control`), single-instance divisor fallback, vertex SSBO `NonWritable` pass, and half-float vertex bitcast validation fixes.
- Eliminated Phase 1 `47.7 FPS` bottlenecks via O(1) dirty-page sync + host command shadow (`pools_sync`: `2.47 ms → 0.01 ms`), dedicated present queue (`DM_VK_PRESENT_QUEUE=1`), barrier coalescing, read-only depth passes, lockless `bind_program`/bank-0 caches, and ADPF core pinning—reaching sustained **59.8–59.97 FPS** across 15-minute 1080p docked soak tests.
- Replayed the Phase 1 and 2 changes at `a482d103` on the release lineage. Licensing follow-ups `0724d576` and `66d7738e` adopted **GPL-3.0-only** for the fork, replaced the compiled-in OFL font, and added corresponding-source packaging.

---

## Upstream Baseline

- Based on [shirai91/nx2android](https://github.com/shirai91/nx2android) `main` (`f451c146`, post-`v0.4.0`) and [seedds/nxnative](https://github.com/seedds/nxnative) (MIT License).
