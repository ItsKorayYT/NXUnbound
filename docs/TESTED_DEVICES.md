# Tested Devices & Verified Hardware Runs

This page records physical Android hardware validated directly by **NXUnbound**, strictly separated from inherited upstream `nx2android` Adreno/Xclipse reports and untested hardware. All numbers below come from real-device measurements with diagnostics disabled unless explicitly labeled.

---

## 1. NXUnbound-Verified Reference Hardware (Stock ARM Mali)

At `v0.5.0-rc1`, the **only** device physically verified by NXUnbound is:

| Field | Specification |
|---|---|
| **SoC / GPU** | MediaTek Dimensity 9500 · **ARM Mali-G1-Ultra MC12** (`vendorID 0x13b5`) |
| **OS / Panel** | Android 16 (SDK 36), non-root stock firmware · `120.19 Hz` display (`8.320 ms` refresh) |
| **Vulkan Driver** | Stock ARM Vulkan `54.1.0` (`0xd801000`, system loader, no custom driver / no PanVK) |
| **Game Mode** | Standard Android Game Mode (no root tweaks) |
| **Verified Title** | *Kirby's Return to Dream Land Deluxe* `1.0.0` (base build `v0`, `01006B601380E000`) |
| **Khronos Validation** | Verified with `libVkLayer_khronos_validation.so` (SDK `1.4.363.1`, `DM_VK_VALIDATE=1`): **0 new validation errors or warnings** across Boot → Title → Hub → Stage 1-1 |

### Verified Performance Progression (`Kirby's Return to Dream Land Deluxe` `1.0.0`, `1920×1080` Docked)

| Milestone | Avg FPS | GPU Busy (p50) | GPU Headroom (<16.67 ms) | Boot → Frame 1 | BC Texture Decode | Thermal Status |
|---|---:|---:|---:|---:|---:|---|
| **Phase 1 Stock Mali Baseline** (`mali-phase1-checkpoint`) | `47.7–48.9` | `14.08 ms` (span) | `< 2.6 ms` | `~3.20 s` | `1,520.5 ms` (CPU 1T) | Status 0 |
| **Phase 2** (`mali-phase2-checkpoint`) | **`59.83–59.97`** | `13.43–13.68 ms` | `~3.0 ms` | `3.20 s` | `1,520.5 ms` (CPU 1T) | Status 0 (15m soak, `31.5–31.7°C`) |
| **Phase 3** (`mali-phase3-checkpoint`) | **`59.77`** | `13.95 ms` | `2.72 ms` | **`1.98–2.16 s`** (`−38.3%`) | `775.6 ms` (CPU 4T) | Status 0 (`27.2°C`) |
| **Phase 4** (`mali-phase4-checkpoint`) | **`59.51–60.0`** | **`10.64 ms`** (`−3.31 ms`) | **`6.03 ms`** (`2.2×` P3) | **`~2.0 s`** | **`10.42 ms`** (`74.4×` faster, GPU compute) | **Status 0** (`24.8–30.6°C`) |
| **RC1 Mali CSF Tuning** (`mali-csf-60fps-checkpoint`, `6e0bb95`) | **`59.98`** Stage 1-1 · **`57.6–58.6`** sustained (`59.89` controlled) World Map · **`60.0`** Hub | Single-queue CSF (`DM_VK_PRESENT_QUEUE=0`) + adaptive `52%`/`72%` ADPF | Stage 1-1 drops **`−52%`** (`123 → 59`, `0` `GPU_BUSY` / `0` `PRESENT_STALL`) | **`~2.0 s`** | **`10.42 ms`** (GPU compute) | **Status 0** |

### RC1 Mali CSF Single-Queue & Adaptive ADPF Verification (`6e0bb95`)
Disabling dual-queue present contention (`DM_VK_PRESENT_QUEUE=0` by default) and tightening the thermally-guarded ADPF target to `52%` under heavy GPU load (`thermal == 0`, `72%` moderate, `100%` idle) produced the following real-device results at `1920×1080` Docked on the same Dimensity 9500 / Mali-G1-Ultra MC12 reference phone:
- **Planet Popstar World Map:** **48.3 FPS → 57.6–58.6 FPS sustained (59.89 FPS controlled)**; frame-time **p95 reduced from 35.4 ms → 19.1 ms** (`−46%`).
- **Cookie Country Stage 1-1 Gameplay:** **59.98 FPS** with dropped frames reduced by **52%** (**123 → 59 drops**) and **0 `GPU_BUSY` / 0 `PRESENT_STALL`** drops.
- **Cookie Country Hub:** **60.0 FPS** sustained.
- **Thermal Status:** Status 0 throughout.

### Earlier RC1 Overlay Bring-Up Check (Pre-`6e0bb95`)
Before `6e0bb95`, four 1080p docked intro and title runs per APK comparing Phase 4 against the redesigned RC1 overlay recorded 59.90 median FPS on Phase 4 and 59.75 on RC1, with 16.64 ms median p95 present interval on both builds (Phase 4 dropped 15 of 6,000 presents; RC1 dropped 24, with one non-repeating 58.24 ms p99 window). Gameplay pacing was subsequently verified on `6e0bb95` above; long-duration soak testing across later worlds, movies, multiplayer, sub-games, and amiibo remains partially unchecked.

### Real-World Extended Manual Gameplay (Phase 4 Flight Recorder `DM_VK_RECORDER=1`)
Across **49,449 frames** (`13.7 minutes` of multi-stage manual gameplay on the reference Dimensity 9500 / Mali-G1-Ultra MC12):
- **Mean / Median 5s FPS:** `59.51 / 59.98 FPS`
- **100% of 5s windows (`163 / 163`)** held `p95 <= 16.65 ms`
- **Zero gameplay windows below 57 FPS** (`−72.3%` fewer `<55 FPS` windows overall)
- **Severe `>25 ms` stutters:** `−39.0%` (`83.6 → 51.0 / 10k frames`)
- **Major `>35 ms` freezes:** `−41.9%` (`32.0 → 18.6 / 10k frames`)
- **Worst BC texture stall:** `286.86 ms → 8.21 ms` (`35×` reduction)
- **`PRESENT_STALL` p99:** `15.80 ms → 1.39 ms` (`11.4×` reduction)
- **Recorder overhead:** `queue_dropped = 0` across >148,000 recorded frames (`~140 KB` RAM ring buffer, zero critical-path disk I/O)

---

## 2. Untested Hardware & Inherited Upstream Reports

NXUnbound **does not claim verified compatibility** on devices that have not been physically tested with NXUnbound:

- **Untested ARM Mali Devices (No Physical NXUnbound Verification Yet):**
  - **MediaTek Dimensity 7400 Ultra (ARM Mali-G615 MC2):** **Untested.** No physical device runs have been captured; the desktop app classifies it as `mali_mid` and applies conservative profile defaults until physical hardware reports are verified.
  - **Other ARM Mali / Immortalis GPUs** (Immortalis-G715, G720, G925, Mali-G610, G710, G78, G77, G68, and legacy Mali-G57/G52/G51/G31/G76/G72/G71/G310): **Untested** by NXUnbound. Runtime Vulkan capability checks and conservative presets are implemented, but real-world compatibility and performance remain unverified.
- **Inherited Upstream `nx2android` Reports (Not Separately Verified by NXUnbound):**
  - Upstream `nx2android` game profiles include community/upstream test records across Snapdragon / Adreno handhelds and tablets (e.g., Adreno 650 / 740 / 750 / 830 with stock Qualcomm or Mesa Turnip drivers) and select Exynos / Xclipse devices. See each game's individual page under `nxnative/dm/games/<title ID>/README.md` for those inherited upstream records. NXUnbound keeps all Mali-specific paths vendor- and capability-gated (`0x13b5`), but has not independently re-verified Adreno or Xclipse hardware.
- **Imagination PowerVR & Other Non-BCn Mobile GPUs:** **Untested / Planned (Roadmap).**

---

## 3. Contributing Additional Device Results

We actively welcome verified test reports on additional **ARM Mali** GPUs (including **Dimensity 7400 Ultra / Mali-G615 MC2**, Immortalis-G715, G720, G925, Mali-G610/G710, Mali-G78), **Samsung Xclipse**, **Qualcomm Adreno**, and **PowerVR** devices. Use the [Compatibility Report template](../.github/ISSUE_TEMPLATE/compatibility_report.yml) and never include private serial numbers, local paths, keys, or game files.
