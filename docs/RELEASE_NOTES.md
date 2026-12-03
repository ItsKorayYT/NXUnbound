# NXUnbound v0.6.0

Adds complete ADB-free installation so you can convert your own Switch games on desktop, copy a single file to your Android phone, install, and play without USB debugging, `adb`, root, Shizuku, or manual `Android/data` placement. The Android native C/Vulkan runtime, Mali optimizations, and game compatibility profiles remain unchanged from `v0.5.0-rc2`.

## What's New

- **Three desktop packaging modes (`--package-format nxpack|standalone|standard`):** Choose **NXPack (`.nxpack`)** for large games (`>4 GiB` ZIP64), **Standalone APK (`.apk`)** for small games (`≤ 1.77 GiB`), or **Standard (APK + Data)** for classic USB/ADB installs in both the desktop GUI and CLI, with live size estimates, storage warnings, and full backward compatibility.
- **NXPack (`.nxpack`) streaming format:** Versioned `ZIP_STORED` ZIP64 archive with instant preview metadata (`header.json`, `artwork.png`), signed `app.apk`, complete game data, and per-file SHA-256 `manifest.json` using bounded 1 MiB streaming I/O. See [NXPack Format](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/NXPACK_FORMAT.md).
- **NXUnbound Installer for Android (`NXUnboundInstaller-v0.6.0.apk`):** Offline, local Android companion app (`org.nxunbound.installer`) with SAF / file-manager opening, metadata & artwork preview, storage checks, `PackageInstaller` APK streaming, and scoped-storage data handoff via a token-authenticated `ContentProvider` verifying caller package and signing certificate SHA-256.
- **Shared Android BootstrapActivity & save protection:** Fast-paths immediately to native execution with zero gameplay overhead once data is installed; handles Standalone APK first-launch extraction, Installer handoff, and manual `.nxpack` SAF fallback with atomic staging, crash recovery (`.nxpack-backup/`), `settings.txt` preservation, and untouched internal saves.

## Downloads

- **Windows x64:** `nxunbound-v0.6.0-windows-x64.zip` — extract the entire archive (keep `_internal` next to `nxunbound.exe`); requires the [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/).
- **Linux x64:** `nxunbound-v0.6.0-linux-x64.AppImage` — requires x86_64 Linux with `glibc 2.34+` (`chmod +x` and run, or use `--appimage-extract-and-run` without FUSE).
- **Android Companion Installer:** `NXUnboundInstaller-v0.6.0.apk` — offline APK for installing `.nxpack` files on Android 10+ (API 29+) without ADB or USB debugging.
- Verify all downloads against `SHA256SUMS.txt`. Full setup guides: [ADB-Free Install Guide](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/ADB_FREE_INSTALL.md) and [Install Guide](https://github.com/ItsKorayYT/NXUnbound/blob/main/packaging/INSTALL.md).

## Verification Scope & Limitations

- **Physical Android Hardware (MediaTek Dimensity 9500 / `MT6993`, ARM Mali-G1-Ultra MC12, stock ARM Vulkan `54.1.0`, Android 16 / SDK 36):**
  - Verified full ADB-free `.nxpack` installation (`5.25 GiB`, `6,109` files) via `NXUnboundInstaller-v0.6.0.apk` and Android 16 scoped storage (`NxPackBridgeProvider`) in **`17.16 s` (`~313 MB/s`)**, peak **`84.2 MiB` PSS** (Installer) / **`70.3 MiB` PSS** (Game `BootstrapActivity` / `DataInstaller`), net storage delta **`+5.31 GiB`** (zero double-copy).
  - Verified first launch, rendering, controls, and 60 FPS gameplay matching `v0.5.0-rc2` (`59.2–60.1 FPS`, `p50/p95/p99 16.65 ms`, GPU compute BC active, ADPF active, `1.67 s` warm boot to Frame 1 with zero `BootstrapActivity` overhead), repeat launch without re-extraction, and `v2 -> v3` `.nxpack` in-place update preserving isolated Kirby saves, `settings.txt`, and `vk_pipeline_cache.bin` (`1,194/1,194` pipelines prewarmed in `166 ms`).
  - Verified Standalone APK (`v1 -> v2`) installation, first-launch extraction, zero repeat extraction on second launch, and save/`settings.txt` preservation on physical Android 16.
  - Other Mali GPUs (including Dimensity 7400 Ultra / Mali-G615 MC2), Adreno, Xclipse, and PowerVR devices have not been physically verified by NXUnbound. See [Tested Devices](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/TESTED_DEVICES.md).
- **Android 15 Emulator (API 35, x86_64):** Verified scoped-storage `content://media/external/downloads/...` handoff, wrong-signer update rejection (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`), and `1.70 GiB` / `2.05 GiB` streaming-signed APK installation.
- **Desktop & JVM Automated Tests:** Verified all 3 packaging modes on Windows (`748` tests) and Linux (`784` tests, GCC/Clang), real `>4.2 GiB` ZIP64 `.nxpack` streaming (`<64 MiB` peak RAM), isolated `5.25 GiB` Kirby `.nxpack` creation (`21–23 s`) + verification (`10.44 s`, `514.2 MB/s`, `10.20 MiB` peak Python RAM) + Standalone preflight refusal, and host-JVM tests for traversal, symlinks, duplicates, corruption, cancellation, and crash rollback.

## Licensing & Corresponding Source

Distributed under `GPL-3.0-only` with preserved upstream MIT and third-party notices ([LICENSE](https://github.com/ItsKorayYT/NXUnbound/blob/main/LICENSE), [THIRD_PARTY_NOTICES.md](https://github.com/ItsKorayYT/NXUnbound/blob/main/THIRD_PARTY_NOTICES.md)). Both `bootstrap.dex` and `NXUnboundInstaller-v0.6.0.apk` are compiled from pure Android framework Java source included in this repository (`nxnative/dm/android/java/` and `android/installer/`) with no third-party Android libraries. Attached compliance assets: `nxunbound-v0.6.0-source.tar.gz`, `nxunbound-v0.6.0-windows-x64-third-party-source.zip`, `nxunbound-v0.6.0-linux-x64-third-party-source.zip`, platform `*-deps.txt`, `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and `SHA256SUMS.txt`.
