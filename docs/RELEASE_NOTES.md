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

- **Desktop & JVM / automated tests:** Verified all 3 packaging modes, real `>4 GiB` ZIP64 `.nxpack` streaming & verification (`<64 MiB` peak Python RAM), isolated *Kirby's Return to Dream Land Deluxe* `>5 GiB` `.nxpack` packaging + Standalone preflight refusal, and host-JVM tests for path traversal, symlinks, duplicates, corruption, cancellation, crash rollback, and save/`settings.txt` preservation.
- **Android 15 Emulator (API 35, x86_64):** Verified `NXUnboundInstaller-v0.6.0.apk`, scoped-storage `content://media/external/downloads/...` `.nxpack` handoff into `BootstrapActivity`, Standalone APK v1 -> v2 save-preserving update, wrong-signer update rejection, and `1.70 GiB` / `2.05 GiB` signed APK installation.
- **Physical Android Hardware:** No physical ARM64 Android device was attached for `v0.6.0` on-device installer validation; physical Vulkan 1.3 gameplay verification remains on MediaTek Dimensity 9500 / ARM Mali-G1-Ultra MC12 (stock Vulkan `54.1.0`, Android 16) from `v0.5.0`. See [Tested Devices](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/TESTED_DEVICES.md).

## Licensing & Corresponding Source

Distributed under `GPL-3.0-only` with preserved upstream MIT and third-party notices ([LICENSE](https://github.com/ItsKorayYT/NXUnbound/blob/main/LICENSE), [THIRD_PARTY_NOTICES.md](https://github.com/ItsKorayYT/NXUnbound/blob/main/THIRD_PARTY_NOTICES.md)). Both `bootstrap.dex` and `NXUnboundInstaller-v0.6.0.apk` are compiled from pure Android framework Java source included in this repository (`nxnative/dm/android/java/` and `android/installer/`) with no third-party Android libraries. Attached compliance assets: `nxunbound-v0.6.0-source.tar.gz`, `nxunbound-v0.6.0-windows-x64-third-party-source.zip`, `nxunbound-v0.6.0-linux-x64-third-party-source.zip`, platform `*-deps.txt`, `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and `SHA256SUMS.txt`.
