# NXUnbound v0.5.0-rc1 — Public Beta

NXUnbound converts your own legally dumped Nintendo Switch games into standalone native Android apps. This first public prerelease provides **Windows x64** (portable ZIP) and **Linux x64** (AppImage) desktop builds, a redesigned Android overlay, Phase 1–4 stock ARM Mali Vulkan work, and the Mali CSF single-queue + adaptive ADPF update (`6e0bb95`).

## What’s new

- **Hardware-aware recommendations:** The desktop app detects the selected Android device and recommends settings using its GPU, Vulkan driver, and game profile. Choose **Recommended**, **Performance**, **Battery Saver**, or **Custom** before creating a port.
- **Separated compatibility evidence:** The Game Library distinguishes NXUnbound physical hardware verification from inherited upstream `nx2android` results. Compatibility metadata can update independently of the desktop app.
- **Verified update checker:** Uses `ItsKorayYT/NXUnbound` over HTTPS. Select the **Prerelease** channel in **Setup & Tools** for beta updates. Downloads verify the published SHA-256 digest and support both Windows `.zip` and Linux `.AppImage` assets.
- **Game artwork & save preservation:** Generated APKs use the game's launcher artwork from your dump when available. Updates retain existing Android app data and saves when the package ID and signing key match.
- **Redesigned Android overlay & runtime:** Includes the updated pause menu, touch layout editor, FPS display, and frametime graph while retaining stock Mali compatibility, GPU compute BC1–BC5/BC7 decoding, parallel prewarming, and refresh-aligned frame pacing.
- **Mali CSF single-queue default & adaptive ADPF heavy-load tier (`6e0bb95`):** Disabling dual-queue present contention (`DM_VK_PRESENT_QUEUE=0` by default) and tightening the thermally-guarded ADPF target to `52%` under heavy GPU load (`thermal == 0`) improved *Kirby's Return to Dream Land Deluxe* `1.0.0` (1920×1080 docked, Dimensity 9500 / ARM Mali-G1-Ultra MC12 / stock ARM Vulkan `54.1.0`, Android 16) on Planet Popstar World Map from **48.3 FPS → 57.6–58.6 FPS sustained (59.89 FPS controlled)** with frame-time p95 cut from **35.4 → 19.1 ms**, achieved **60.0 FPS** in Cookie Country Hub, and reduced Stage 1-1 gameplay dropped frames by **52%** (**123 → 59 drops**, **0 `GPU_BUSY` / 0 `PRESENT_STALL` drops**, **59.98 FPS**) at Thermal Status 0.
- **Performance flight recorder & diagnostic export:** Toggle `DM_VK_RECORDER=1` from the GUI or `porter diagnostics recorder`, and export privacy-sanitized diagnostic bundles (`porter diagnostics export`) with no saves, keys, or device serials.

## Install and try the beta

### Windows x64 (Portable ZIP)
1. Download `nxunbound-v0.5.0-rc1-windows-x64.zip` and verify its SHA-256 against `SHA256SUMS.txt`.
2. Extract the entire ZIP and run `nxunbound.exe`. Windows 10 or 11 x64 requires the [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/). Keep the `_internal` folder next to `nxunbound.exe`.

### Linux x64 (AppImage)
1. Download `nxunbound-v0.5.0-rc1-linux-x64.AppImage` and verify its SHA-256 against `SHA256SUMS.txt`.
2. Requires an x86_64 Linux desktop with **glibc 2.34+** (e.g. Ubuntu 22.04+, Debian 12+, Fedora 35+, Arch Linux, AlmaLinux/RHEL 9+) and standard system X11/Wayland graphics libraries (`libxcb-cursor0` on Ubuntu/Debian for X11).
3. Make it executable and launch:
   ```bash
   chmod +x nxunbound-v0.5.0-rc1-linux-x64.AppImage
   ./nxunbound-v0.5.0-rc1-linux-x64.AppImage
   ```
   If FUSE 2/3 is unavailable, launch with `--appimage-extract-and-run`.

### First-run setup (both platforms)
1. Open **Setup & Tools** to download or configure Android NDK r27c, .NET SDK 10, and Android platform-tools (`adb`). The desktop bundles include their own pinned Python 3.12.14 runtime.
2. Select your own `prod.keys` and game dump, inspect detected hardware/compatibility status, then build and install the APK + external data pack.

## Verified hardware, untested devices, and known limitations

- **Verified by NXUnbound:** Only **MediaTek Dimensity 9500 / ARM Mali-G1-Ultra MC12** (stock non-root ARM Vulkan `54.1.0`, Android 16, `120.19 Hz` display) running *Kirby's Return to Dream Land Deluxe* `1.0.0` (base build `v0`) has physical NXUnbound verification. Full progression and earlier RC1 overlay intro/title checks are recorded in [Tested Devices](TESTED_DEVICES.md).
- **Untested by NXUnbound:** All other ARM Mali devices—including **MediaTek Dimensity 7400 Ultra (ARM Mali-G615 MC2)**, Immortalis-G715/G720/G925, Mali-G610/G710/G78, and legacy Mali GPUs—as well as **Qualcomm Adreno**, **Samsung Xclipse**, and **Imagination PowerVR** have **not** been physically verified by NXUnbound. Upstream `nx2android` profiles (primarily Adreno/Turnip and select Xclipse community entries) are clearly separated in the Game Library and [Compatibility Matrix](COMPATIBILITY_MATRIX.md). Devices without a matching verified record receive conservative profile defaults.
- **Known limitations:** Prebuilt downloads are provided for **Windows x64** and **Linux x64** (macOS Apple silicon and Linux arm64 remain build-from-source targets). Individual games may require user-supplied console firmware (`--firmware`) or shared fonts (`--shared-font`). For Kirby 1.0.0, movies, multiplayer, sub-games, and amiibo remain partially unchecked, and an upstream SDK yield watchdog log message at `sdk+0xe3b110` can appear while gameplay remains responsive.

## Licensing & Corresponding Source

This release is distributed under **GPL-3.0-only** while preserving upstream **MIT** and third-party notices. Alongside both platform binaries, this release provides:
- `nxunbound-v0.5.0-rc1-source.tar.gz` — exact NXUnbound Git source archive matching `RELEASE_COMMIT.txt`
- `nxunbound-v0.5.0-rc1-windows-x64-third-party-source.zip` & `nxunbound-v0.5.0-rc1-windows-x64-deps.txt`
- `nxunbound-v0.5.0-rc1-linux-x64-third-party-source.zip` & `nxunbound-v0.5.0-rc1-linux-x64-deps.txt`
- `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and unified `SHA256SUMS.txt`

See [Third-Party Notices](../THIRD_PARTY_NOTICES.md) and [Installing NXUnbound](../packaging/INSTALL.md) for full licensing, LGPL relinking, and setup details.
