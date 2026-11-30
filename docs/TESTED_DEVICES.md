# Tested Devices & Verified Hardware Runs

This page records physical Android hardware validated with **NXUnbound** (focusing on stock ARM Mali Vulkan runs alongside upstream-inherited Adreno/Xclipse device notes). All numbers below come from real-device measurements with diagnostics disabled unless explicitly labeled.

---

## 1. Primary Reference Hardware (Stock ARM Mali)

| Field | Specification |
|---|---|
| **SoC / GPU** | MediaTek Dimensity 9500 · **ARM Mali-G1-Ultra MC12** (`vendorID 0x13b5`) |
| **OS / Panel** | Android 16 (SDK 36), non-root stock firmware · `120.19 Hz` display (`8.320 ms` refresh) |
| **Vulkan Driver** | Stock ARM Vulkan `54.1.0` (`0xd801000`, system loader, no custom driver / no PanVK) |
| **Game Mode** | Standard Android Game Mode (no root tweaks) |
| **Khronos Validation** | Verified with `libVkLayer_khronos_validation.so` (SDK `1.4.363.1`, `DM_VK_VALIDATE=1`): **0 new validation errors or warnings** across Boot → Title → Hub → Stage 1-1 |

### Verified Performance Progression (`Kirby's Return to Dream Land Deluxe`, `1920×1080` Docked)

| Milestone | Avg FPS | GPU Busy (p50) | GPU Headroom (<16.67 ms) | Boot → Frame 1 | BC Texture Decode | Thermal Status |
|---|---:|---:|---:|---:|---:|---|
| **Phase 1 Stock Mali Baseline** | `47.7–48.9` | `14.08 ms` (span) | `< 2.6 ms` | `~3.20 s` | `1,520.5 ms` (CPU 1T) | Status 0 |
| **Phase 2 (`mali-phase2-checkpoint`)** | **`59.83–59.97`** | `13.43–13.68 ms` | `~3.0 ms` | `3.20 s` | `1,520.5 ms` (CPU 1T) | Status 0 (15m soak, `31.5–31.7°C`) |
| **Phase 3 (`mali-phase3-checkpoint`)** | **`59.77`** | `13.95 ms` | `2.72 ms` | **`1.98–2.16 s`** (`-38.3%`) | `775.6 ms` (CPU 4T) | Status 0 (`27.2°C`) |
| **Phase 4 (`mali-phase4-checkpoint`)** | **`59.51–60.0`** | **`10.64 ms`** (`-3.31 ms`) | **`6.03 ms`** (`2.2×` P3) | **`~2.0 s`** | **`10.42 ms`** (`74.4×` faster, GPU compute) | **Status 0** (`24.8–30.6°C`) |

### RC1 overlay verification

Four 1080p docked intro and title runs per APK on the same Mali device recorded 59.90 median FPS on Phase 4 and 59.75 on RC1. Median p95 present interval was 16.64 ms on both builds. Phase 4 dropped 15 of 6,000 presents and RC1 dropped 24. One RC1 p99 window reached 58.24 ms and did not recur in repeat runs. Sustained gameplay and frame pacing parity for RC1 remain unverified.

### Real-World Extended Manual Gameplay (Phase 4 Flight Recorder `DM_VK_RECORDER=1`)
Across **49,449 frames** (`13.7 minutes` of multi-stage manual gameplay):
- **Mean / Median 5s FPS:** `59.51 / 59.98 FPS`
- **100% of 5s windows (`163 / 163`)** held `p95 <= 16.65 ms`
- **Zero gameplay windows below 57 FPS** (`-72.3%` fewer `<55 FPS` windows overall)
- **Severe `>25 ms` stutters:** `-39.0%` (`83.6 → 51.0 / 10k frames`)
- **Major `>35 ms` freezes:** `-41.9%` (`32.0 → 18.6 / 10k frames`)
- **Worst BC texture stall:** `286.86 ms → 8.21 ms` (`35×` reduction)
- **`PRESENT_STALL` p99:** `15.80 ms → 1.39 ms` (`11.4×` reduction)
- **Recorder overhead:** `queue_dropped = 0` across >148,000 recorded frames (`~140 KB` RAM ring buffer, zero critical-path disk I/O)

---

## 2. Other Device Families (Inherited Upstream & Community)

Upstream `nx2android` game profiles include verified runs across Snapdragon / Adreno handhelds and tablets (e.g., Adreno 650 / 740 / 750 / 830 with stock Qualcomm or Mesa Turnip drivers) and Exynos / Xclipse devices. See each game's individual page under `nxnative/dm/games/<title ID>/README.md` for per-title tested devices and driver notes.

---

## 3. Contributing Additional Device Results

We actively welcome verified test reports on additional **ARM Mali** GPUs (Immortalis-G715, G720, G925, Mali-G610/G615/G710, Mali-G78), **Samsung Xclipse**, **Qualcomm Adreno**, and **PowerVR** devices. Use the [Compatibility Report template](../.github/ISSUE_TEMPLATE/compatibility_report.yml) and never include private serial numbers, local paths, keys, or game files.
