# NXUnbound v0.5.0-rc1 — Public beta

NXUnbound converts your own Nintendo Switch game dumps into Android apps. The first public beta includes a portable Windows x64 desktop app, a redesigned Android overlay, and the Phase 1–4 stock Mali Vulkan work.

## What’s new

- The desktop app detects the selected Android device and recommends settings using its GPU, Vulkan driver, and game profile. You can choose Recommended, Performance, Battery Saver, or Custom before creating a port.
- The Game Library shows NXUnbound hardware evidence alongside inherited upstream results. The compatibility database can update independently of the desktop app.
- The update checker uses `ItsKorayYT/NXUnbound`. Select the Prerelease channel in Setup & Tools for beta updates. Downloads require the published SHA-256 digest and are extracted by the user.
- Android APKs use the game's launcher artwork when your dump includes it. APK updates require the existing signing key to keep Android app data and saves. Benchmark tools use dedicated Android packages.
- The Android overlay includes the redesigned pause menu, touch layout editor, FPS display, and frametime graph. The runtime retains stock Mali compatibility, GPU BC decoding, parallel prewarming, and refresh-aligned frame pacing.
- **Mali CSF single-queue default & adaptive ADPF heavy-load tier (`6e0bb95`):** Disabling dual-queue present contention (`DM_VK_PRESENT_QUEUE=0` by default) and tightening the thermally-guarded ADPF target to `52%` under heavy GPU load (`thermal == 0`) improved Kirby's Return to Dream Land Deluxe (1920×1080 docked, Dimensity 9500 / Mali-G1-Ultra MC12 / stock ARM Vulkan 54.1.0) on Planet Popstar World Map from **48.3 FPS → 57.6–58.6 FPS sustained (59.89 FPS controlled)** with frame-time p95 cut from **35.4 → 19.1 ms**, and reduced Stage 1-1 gameplay dropped frames by **52%** (**123 → 59 drops**, **0 `GPU_BUSY` / 0 `PRESENT_STALL` drops**, **59.98 FPS**).
- **Performance flight recorder & diagnostic export:** Toggle `DM_VK_RECORDER=1` from the GUI or `porter diagnostics recorder` and export sanitized diagnostic bundles (`porter diagnostics export`) with no saves or device serials.

## Install and try the beta

1. Download the Windows x64 ZIP and verify its SHA-256 against `SHA256SUMS.txt`.
2. Extract the entire ZIP and run `nxunbound.exe`. Windows 10 or 11 needs the Microsoft Visual C++ v14 x64 Redistributable. Keep the `_internal` folder next to the executable.
3. Use Setup & Tools to configure Android NDK r27c, .NET SDK 10, and optionally Android platform-tools. These tools are needed for conversion or device access. The desktop app includes its Python runtime.
4. Select your own game dump and `prod.keys`, check the game and device in the app, then create the APK and its data pack. Keep both together for installation.

## Compatibility and limitations

- Kirby’s Return to Dream Land Deluxe 1.0.0 is the reference title for stock Mali-G1-Ultra testing. Review the measured RC1 intro and title results and the separate Phase 4 gameplay results in [Tested Devices](TESTED_DEVICES.md).
- Recommendations are conditional on hardware and game evidence. Devices without a matching record use conservative profile defaults. The compatibility matrix separates tested configurations from inherited and untested ones.
- The release download is a Windows x64 beta. ADB access and the Android device’s Vulkan capabilities affect the conversion and installation experience. Console fonts or firmware may be necessary for individual games.
- Linux regression fixtures now exercise the current runtime interfaces, including both Mali cache-cleaning paths. See the verification report for checks that required unavailable toolchains or hardware.

The release provides the NXUnbound source archive, a separate third-party source archive, a dependency manifest, and SHA-256 checksums. See [Third-Party Notices](../THIRD_PARTY_NOTICES.md) for the applicable terms and [Installing NXUnbound](../packaging/INSTALL.md) for detailed setup.
