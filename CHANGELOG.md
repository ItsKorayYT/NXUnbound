# Changelog

All notable changes to **NXUnbound** are documented in this file.  
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and Semantic Versioning (`0.MINOR.PATCH` while pre-1.0).

---

## [0.6.3] — 2026-12-10

### Yoshi's Crafted World Bring-Up, Mali Vulkan/Memory/Audio Fixes & Automatic Workspace Cleanup
- **Playable profile for *Yoshi's Crafted World* (`01006000040C2000`):** Added profile (`games/01006000040C2000/android.tsv`, `data/nxunbound_compat.json`) verified at locked 60 FPS with 0 glitches on Dimensity 9500 (ARM Mali-G1-Ultra MC12, Vulkan 1.3.305, driver 54.1.0, Android 16).
- **Vulkan & Mali runtime improvements (`nxnative/dm/android/`):**
  - **FP16 render-target clamping (`DM_VK_FP16_CLAMP`, default on):** Clamps fragment outputs targeting `R16*_SFLOAT` attachments to finite half-float range in SPIR-V so Mali GPUs never propagate `NaN`/`Inf` into bloom/post-process passes.
  - **GPU compute BC decode in `copy_b2t`:** Routes Mali block-compressed buffer-to-texture uploads directly through GPU compute BC1–BC5/BC7 decoding, cutting UE4 stage-load CPU decode stalls from ~6.5 s to ~1.5 s.
  - **Texture VRAM & memory-pool reclamation (`DM_VK_TEX_BUDGET_MB`, `vk_tex_sweep`, `vk_imgblk_trim`, `vk_zcf_trim`):** Tracks live `(pool, off)` texture references to reclaim finalized idle images, enforces a GPU texture budget on pure-packaged textures, and frees idle zero-copy AHB pools and empty image memory blocks — reducing sustained UE4 PSS from ~5.4 GB (OOM) to ~3.84 GB.
  - **Mali lazy zero-copy cache-clean & AudioOut multi-release:** Flushes ARM64 CPU caches (`DC CVAC` + `DSB ISH`) when backing cached AHB pools mid-submission, defaults lazy backing to non-buffer pools, and fixes multi-buffer `AudioOut` release queue stalls.
- **Shader translation speed & correctness (`nxnative/dm/gfx/shaders/`):** Fixed `int_inputs` mask handling and `BranchElimination` SSA rewrites, and sped up Vulkan shader bundle builds.
- **Automatic intermediate build/stage cleanup (`packaging/prune_workspace.py`, `porter/pipeline.py`, `packaging/build_bundle.py`):** Automatically cleans up temporary build/stage directories after packaging and adds a workspace pruning tool.
- **Kirby automatic system font & build guard (`porter/fontcheck.py`, `porter/pipeline.py`, `gui/app.py`, `porter/recommend.py`, `porter/config.py`):** Automatically selects a font containing glyph U+25A1 (console firmware → `--shared-font` / saved `shared_font` → PC `.ttf`) for games requiring the standard shared font and blocks builds when none is available instead of producing a crashing package.
- **Release tooling (`packaging/publish_release.py`):** Match untagged draft releases by title during resumable uploads.

---

## [0.6.2] — 2026-12-04

### Faster Desktop Startup & Streamlined Release Pipeline
- **3.5× faster desktop app startup (`gui/app.py`, `packaging/nx2android.py`):**
  - Lazily constructs non-active sidebar tabs (`Setup and tools`, `Game library`, `Save manager`, `Diagnostics`) on first visit instead of building all 5 tabs eagerly at boot.
  - Eliminated all 5 synchronous subprocess spawns during `Window.__init__`: runs toolchain checks off the UI thread in-process (`_DoctorCheckThread`) and defers ADB device discovery until after the window's first paint.
  - Lazily imports modal dialogs (`gui.dialogs`) on demand and skips `multiprocessing`/`runpy` imports on normal GUI launches in the frozen launcher.
- **Faster release builds & compliance hosting (`packaging/build_bundle.py`, `packaging/publish_release.py`, `.github/workflows/release*.yml`):**
  - Pinned the immutable CPython 3.12.14 / Qt 6.12.0 third-party corresponding source archives to a permanent compliance release (`third-party-sources-20260825`) referenced by `CORRESPONDING_SOURCE.txt`, shrinking normal release uploads by ~6× (~1.63 GB → ~260 MB) with full GPLv3/LGPLv3 compliance.
  - Added cached GitHub Actions release workflows (including a unified `.github/workflows/release.yml`), `--no-clean` local fast-iteration flag, and a resumable per-file release uploader (`packaging/publish_release.py`).
- **Unchanged Android runtime & ADB-free pipeline:** Zero modifications to the Android native C/Vulkan runtime, Mali optimizations, NXPack format, or game profiles.

---

## [0.6.1] — 2026-12-04

### Windows Taskbar Icon Fix
- **Windows 10/11 taskbar & Alt+Tab icon (`gui/app.py`, `packaging/nx2android.spec`):** Set `SetCurrentProcessExplicitAppUserModelID('org.nxunbound.desktop')` before `QApplication`, bundled multi-resolution `packaging/nxunbound.ico` (`16`–`256 px`) inside the frozen Windows bundle, applied it to both `QApplication` and `Window`, and set native Win32 `WM_SETICON` / `SetClassLongPtrW` (`GCLP_HICON` / `GCLP_HICONSM`) handles so the NXUnbound icon displays crisply in the Windows taskbar and Alt+Tab switcher.
- **Unchanged Android runtime & ADB-free pipeline:** Zero modifications to the Android native C/Vulkan runtime, Mali optimizations, NXPack format, or game profiles.

---

## [0.6.0] — 2026-12-03

### ADB-Free Installation, NXPack Format & NXUnbound Installer for Android
- **Desktop packaging modes (`--package-format nxpack|standalone|standard`):** Added NXPack (`.nxpack`), Standalone APK (`.apk`), and existing Standard (APK + Data) packaging modes to both the desktop GUI (`gui/app.py`) and CLI (`porter/cli.py`, `porter/pipeline.py`), complete with estimated output sizes, device storage requirements, compatibility warnings, and full backward compatibility with existing commands and profiles.
- **NXPack (`.nxpack`) v1 streaming archive format (`porter/nxpack.py`, `docs/NXPACK_FORMAT.md`):** Versioned, large-file-safe ZIP64 `ZIP_STORED` archive containing instant-preview `header.json`, optional `artwork.png`, signed `app.apk`, complete generated `data/` tree, and trailing SHA-256 `manifest.json` bound to `header_sha256`. Uses bounded 1 MiB streaming I/O (zero full-archive RAM buffering, zero recompression overhead, zero decompression bombs) and rejects dumps, `prod.keys`, signing keys, saves, symlinks, path traversal, duplicates, and `DM_SAVE=` overrides. Added `porter nxpack inspect|verify|create`.
- **NXUnbound Installer for Android (`android/installer/`, `NXUnboundInstaller-v0.6.0.apk`):** Offline, local native Android companion app (`org.nxunbound.installer`, obsidian-violet branding) supporting Storage Access Framework (SAF) file selection and file-manager `ACTION_VIEW`/`ACTION_SEND`, instant artwork/metadata preview, storage & integrity checks, official `PackageInstaller` APK streaming, scoped-storage handoff via token-authenticated `NxPackBridgeProvider` (`exported=false`, verifying caller package and signing certificate SHA-256), cancellation, and Launch Game. Requests only `REQUEST_INSTALL_PACKAGES` (no `INTERNET` or `QUERY_ALL_PACKAGES`).
- **Standalone APK mode & streaming APK v2 signer (`nxnative/dm/android/apk/apksign.py`, `mkapk.py`):** Added bounded-memory streaming ZIP + streaming 1 MiB APK Signature Scheme v2 signing for embedding game assets under `assets/nxpack_embedded/`, with empirical Android preflight guard (`1,900,000,000` bytes / `~1.77 GiB`, `60,000` files) recommending `.nxpack` for larger games.
- **Shared Android BootstrapActivity & save-safe importer (`nxnative/dm/android/java/org/nx2a/`):** Pure Android framework DEX (`bootstrap.dex`, compiled reproducibly via `porter/android_dex.py`) that fast-paths directly to `NativeActivity` with zero gameplay overhead when game data is installed, handles first-launch Standalone APK extraction, authorized `org.nxunbound.action.IMPORT_NXPACK` handoff, and manual SAF `.nxpack` selection. Stages into `.nxpack-staging/`, atomically swaps with `.nxpack-backup/` crash recovery, preserves user `settings.txt`, and never touches internal app save storage (`internalDataPath/save/`).
- **Unchanged Android native C/Vulkan runtime:** Zero modifications to the native C/Vulkan runtime, Mali optimizations, shaders, or game profiles.

---

## [0.5.0-rc2] — 2026-12-03

### Windows Packaging Hotfix & HTTPS Verification
- **Clean official CPython Windows build:** Rebuilt the Windows x64 portable bundle from a clean, standalone CPython `3.12.14` (`python-build-standalone 20260825`, SHA-256 verified) environment completely independent of Codex/AI-agent runtimes, resolving the `v0.5.0-rc1` Windows HTTPS `FileNotFoundError` in `ssl.SSLContext.__new__` that broke the update checker and Setup & Tools dependency downloads.
- **Build-runtime cleanliness guard & frozen HTTPS checks:** Added `verify_clean_build_runtime()` and `verify_frozen_https()` to `packaging/build_bundle.py` (and enabled `--check-live-https` in `.github/workflows/release-windows.yml` and `.github/workflows/release-linux.yml`) so builds refuse non-standard/patched `ssl.py` runtimes and verify TLS certificate + hostname validation (`CERT_REQUIRED`, `check_hostname=True`).
- **Packaging HTTPS regression tests:** Added `tests/test_packaging_https.py` covering clean runtime validation, strict TLS certificate/hostname verification, HTTPS-only updater checks, and opt-in live HTTPS / standalone executable update-checker verification.
- **Unchanged Android runtime:** No changes to the Android runtime, Mali Vulkan optimizations, or game compatibility profiles compared to `v0.5.0-rc1`.

---

## [0.5.0-rc1] — 2026-12-02

### Mali CSF 60 FPS Tuning, Diagnostics & Release Packaging
- **Mali CSF single-queue default & adaptive ADPF heavy-load tier (`6e0bb95`, tag `mali-csf-60fps-checkpoint`):** Changed `DM_VK_PRESENT_QUEUE` default to `0` to avoid Mali CSF dual-CSG queue contention and added a thermally-guarded `52%` ADPF target tier under heavy GPU load (`thermal == 0`, `72%` moderate, `100%` idle). On Dimensity 9500 / ARM Mali-G1-Ultra MC12 (`54.1.0`, Android 16, 1080p docked *Kirby's Return to Dream Land Deluxe* `1.0.0`), Planet Popstar World Map rose from **48.3 → 57.6–58.6 FPS sustained (59.89 FPS controlled)** with p95 cut **35.4 → 19.1 ms**, Cookie Country Hub held **60.0 FPS**, and Stage 1-1 dropped frames fell **52%** (**123 → 59**, **0 `GPU_BUSY` / 0 `PRESENT_STALL`**, **59.98 FPS**) at Thermal Status 0.
- **Flight recorder controls & diagnostic export (`b194ec5`):** Added GUI and CLI (`porter diagnostics recorder` / `porter diagnostics export`) controls to toggle `DM_VK_RECORDER=1` on installed apps without touching saves and export sanitized diagnostic archives with no keys, saves, or device serials. Promoted `DM_VK_RECORDER` to `porter` scope in `nxnative/dm/settings.tsv`.
- **Reproducible Windows x64 & Linux x64 release packaging:** Pinned both Windows x64 ZIP and Linux x64 AppImage builds to `python-build-standalone 20260825` (CPython `3.12.14`) and `PySide6-Essentials 6.12.0` (`glibc 2.34+` on Linux, avoiding host OS `.so` bundling), added `packaging/collect_linux_sources.py`, `packaging/linux-x64-requirements.txt`, `packaging/linux-native-sources.json`, `packaging/LINUX_NATIVE_NOTICES.txt`, `packaging/QT_LINUX_NOTICES.txt`, and `packaging/APPIMAGE_RUNTIME_LICENSE.txt`, and deduplicated `BUILD_PYTHON_DEPS.txt`.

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
