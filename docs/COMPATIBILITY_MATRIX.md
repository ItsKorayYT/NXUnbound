# Compatibility Matrix & GPU Support

NXUnbound runs Switch ARM64 binaries natively on Android and translates NVN graphics to Vulkan 1.3. Compatibility depends on both the **game profile** (`nxnative/dm/games/<title ID>/android.tsv`) and the **device GPU / Vulkan driver**.

---

## 1. Status Legend

| Status | Meaning |
|---|---|
| **Playable** | Boots reliably, renders accurately, and plays through normal gameplay with acceptable frame pacing. |
| **WIP** | Playable in part, but has known visual, audio, performance, or progression issues. |
| **Boots** | Reaches menus or early scenes; not yet verified for sustained gameplay. |
| **Experimental** | Early bring-up profile or unported title tested via `--experimental`. |

---

## 2. GPU Backend Matrix

| GPU Family | Vulkan Driver Path | BC1–BC7 Textures | Current NXUnbound Status | Notes |
|---|---|---|---|---|
| **ARM Mali (Valhall / 5th Gen, e.g. G715 / G720 / G925 / G1-Ultra)** | Stock Android system Vulkan driver (non-root) | GPU Compute Decoder (`bc_dec.comp`) + CPU fallback for tiny mips/BC6H | **Primary Focus (Active)** | Phase 1–4 + Mali CSF tuning (`6e0bb95`): clip-depth remap, GPU BC decode, fast dirty-page sync, single-queue CSF submission (avoids dual-CSG contention), adaptive early kick, thermally-guarded adaptive ADPF (`52%` heavy / `72%` moderate), refresh-locked pacing. |
| **Qualcomm Adreno (Snapdragon)** | Stock Qualcomm Vulkan or Mesa Turnip (`--vulkan-driver`) | Hardware BCn | **Supported (Inherited & Preserved)** | All Mali optimizations are capability- and vendor-gated (`0x13b5`) so Adreno/Turnip behavior remains intact. |
| **Samsung Xclipse (RDNA / Exynos 2200+)** | Stock Android Vulkan driver | Hardware BCn | **Supported (Community Tested)** | Uses standard Vulkan 1.3 path; broader tuning planned on roadmap. |
| **Imagination PowerVR / Other Non-BCn Mobile GPUs** | Stock Android Vulkan driver | GPU Compute Decoder candidate | **Planned (Roadmap)** | General-purpose compute BC decoder and clip-depth remap lay the foundation for future bring-up. |

---

## 3. Game Profile Matrix

The generated Android catalog is available in the [README games table](../README.md#games) and the app’s Game Library. The library shows upstream results alongside NXUnbound evidence. The Recommended preset applies the reference configuration when the detected GPU, SoC, driver, Android SDK, game build, and minimum runtime match the recorded run. Other configurations use profile defaults or conservative hardware settings. [Tested Devices](TESTED_DEVICES.md)

### Highlighted Mali-Verified Titles

| Game | Title ID | Version | GPU / Driver | Mode | Measured Result | Notes |
|---|---|---|---|---|---|---|
| **Kirby's Return to Dream Land Deluxe** | `01006B601380E000` | `1.0.0` | ARM Mali-G1-Ultra MC12 · Stock `54.1.0` | `1920×1080` Docked, 60 FPS | **59.98 FPS** Stage 1-1 gameplay (−52% drops, 0 `GPU_BUSY` / 0 `PRESENT_STALL`); **57.6–59.9 FPS** Planet Popstar World Map (up from 48.3 FPS, p95 35.4 → 19.1 ms); **60.0 FPS** Cookie Country Hub | Verified on `mali-csf-60fps-checkpoint` (`6e0bb95`, Thermal Status 0) alongside Phase 4 15-min soak and 13.7-min multi-stage manual gameplay. See [MALI_DEVELOPMENT.md](MALI_DEVELOPMENT.md). |

*Tested another title on ARM Mali, Xclipse, or Adreno? Open a [Device / Game Compatibility Report](../.github/ISSUE_TEMPLATE/compatibility_report.yml) with your sanitized metrics!*

---

## 4. Compatibility Report Template (For PRs)

When adding a verified row to this page or to a game's `README.md`, include:
- Exact Game Title, Title ID, and update version
- Device model, Android version, SoC/GPU, and Vulkan driver version
- Docked vs Handheld mode and any build flags (`--fps60`, `--mt-replay`, `--alias-headroom`)
- Measured FPS / frametime / thermal status and any known visual or audio quirks
