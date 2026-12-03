# NXUnbound v0.5.0-rc2 — Public Beta (Windows Packaging Hotfix)

NXUnbound converts your own legally dumped Nintendo Switch games into standalone native Android apps. This `v0.5.0-rc2` prerelease is a **packaging hotfix** for `v0.5.0-rc1` that rebuilds the **Windows x64** portable bundle from a clean, standalone CPython `3.12.14` (`python-build-standalone 20260825`) environment so HTTPS certificate validation, the built-in update checker, and Setup & Tools toolchain downloads work out of the box.

> **Upgrading from `v0.5.0-rc1`:** Windows users on `v0.5.0-rc1` **must** manually download `v0.5.0-rc2` because the `v0.5.0-rc1` Windows ZIP froze a host-patched `ssl.py` that broke HTTPS inside `nxunbound.exe`. The Android runtime, Mali Vulkan optimizations, and game compatibility are unchanged from `v0.5.0-rc1`.

## What changed in `v0.5.0-rc2`

- **Fixed Windows x64 HTTPS (`ssl.SSLContext`):** Rebuilt `nxunbound-v0.5.0-rc2-windows-x64.zip` from a clean, SHA-256-verified CPython `3.12.14` environment independent of any Codex or AI-agent runtime. TLS certificate and hostname verification (`CERT_REQUIRED`, `check_hostname=True`) remain fully enabled, and the live update checker, Setup & Tools dependency downloads, and standalone game conversion have been verified on Windows.
- **Build-runtime guard & live HTTPS packaging checks:** `packaging/build_bundle.py` now refuses to build from non-standard/patched `ssl.py` runtimes and validates frozen TLS initialization (plus optional `--check-live-https` verification of certificate validation and `porter update check`).
- **Packaging HTTPS regression tests:** Added `tests/test_packaging_https.py` to prevent future runtime contamination or broken TLS validation in packaged builds.
- **Matching Windows & Linux release set:** Provides freshly built `v0.5.0-rc2` Windows x64 ZIP and Linux x64 AppImage binaries, matching source snapshot, third-party source archives, and unified `SHA256SUMS.txt`.

## Highlights from `v0.5.0-rc1` (included unchanged)

- **Hardware-aware recommendations:** Detects the selected Android device and recommends settings using its GPU, Vulkan driver, and game profile (**Recommended**, **Performance**, **Battery Saver**, or **Custom**).
- **Separated compatibility evidence:** Distinguishes NXUnbound physical hardware verification from inherited upstream `nx2android` results.
- **Verified update checker:** Uses `ItsKorayYT/NXUnbound` over HTTPS. Select the **Prerelease** channel in **Setup & Tools** for beta updates. Downloads verify the published SHA-256 digest and support both Windows `.zip` and Linux `.AppImage` assets.
- **Redesigned Android overlay & Mali CSF tuning (`6e0bb95`):** Includes the updated pause menu, touch layout editor, FPS/frametime HUD, flight recorder controls (`DM_VK_RECORDER=1` / `porter diagnostics export`), GPU compute BC1–BC5/BC7 decoding, parallel prewarming, single-queue Mali CSF default (`DM_VK_PRESENT_QUEUE=0`), and thermally-guarded adaptive ADPF (`52%` heavy GPU load tier). On *Kirby's Return to Dream Land Deluxe* `1.0.0` (1920×1080 docked, Dimensity 9500 / ARM Mali-G1-Ultra MC12 / stock ARM Vulkan `54.1.0`, Android 16), Planet Popstar World Map rose from **48.3 FPS → 57.6–58.6 FPS sustained (59.89 FPS controlled)** with p95 cut **35.4 → 19.1 ms**, Cookie Country Hub held **60.0 FPS**, and Stage 1-1 dropped frames fell **52%** (**123 → 59 drops**, **0 `GPU_BUSY` / 0 `PRESENT_STALL`**, **59.98 FPS**) at Thermal Status 0.

## Install and try the beta

### Windows x64 (Portable ZIP)
1. Download `nxunbound-v0.5.0-rc2-windows-x64.zip` and verify its SHA-256 against `SHA256SUMS.txt`.
2. Extract the entire ZIP and run `nxunbound.exe`. Windows 10 or 11 x64 requires the [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/). Keep the `_internal` folder next to `nxunbound.exe`.

### Linux x64 (AppImage)
1. Download `nxunbound-v0.5.0-rc2-linux-x64.AppImage` and verify its SHA-256 against `SHA256SUMS.txt`.
2. Requires an x86_64 Linux desktop with **glibc 2.34+** (e.g. Ubuntu 22.04+, Debian 12+, Fedora 35+, Arch Linux, AlmaLinux/RHEL 9+) and standard system X11/Wayland graphics libraries (`libxcb-cursor0` on Ubuntu/Debian for X11).
3. Make it executable and launch:
   ```bash
   chmod +x nxunbound-v0.5.0-rc2-linux-x64.AppImage
   ./nxunbound-v0.5.0-rc2-linux-x64.AppImage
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
- `nxunbound-v0.5.0-rc2-source.tar.gz` — exact NXUnbound Git source archive matching `RELEASE_COMMIT.txt`
- `nxunbound-v0.5.0-rc2-windows-x64-third-party-source.zip` & `nxunbound-v0.5.0-rc2-windows-x64-deps.txt`
- `nxunbound-v0.5.0-rc2-linux-x64-third-party-source.zip` & `nxunbound-v0.5.0-rc2-linux-x64-deps.txt`
- `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and unified `SHA256SUMS.txt`

See [Third-Party Notices](../THIRD_PARTY_NOTICES.md) and [Installing NXUnbound](../packaging/INSTALL.md) for full licensing, LGPL relinking, and setup details.
