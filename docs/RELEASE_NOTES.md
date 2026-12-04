# NXUnbound v0.6.1

Patch release fixing the missing Windows 10/11 taskbar and Alt+Tab icon on the standalone desktop app. The Android native C/Vulkan runtime, Mali optimizations, NXPack format, and game profiles remain unchanged from `v0.6.0`.

## Changes

- **Windows taskbar & Alt+Tab icon fix (`gui/app.py`, `packaging/nx2android.spec`):** Sets `SetCurrentProcessExplicitAppUserModelID('org.nxunbound.desktop')` before `QApplication`, bundles multi-size `nxunbound.ico` (`16`–`256 px`) inside the Windows bundle, applies it to both `QApplication` and `Window`, and binds native Win32 `WM_SETICON` and `GCLP_HICON` / `GCLP_HICONSM` class icons.
- Added GUI regression test coverage (`tests/test_gui_inspect.py`).

## Downloads

- **Windows x64:** `nxunbound-v0.6.1-windows-x64.zip` — extract the full archive (keep `_internal` next to `nxunbound.exe`); includes bundled `NXUnboundInstaller-v0.6.1.apk`; requires the [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/).
- **Linux x64:** `nxunbound-v0.6.1-linux-x64.AppImage` — requires x86_64 Linux with `glibc 2.34+` (`chmod +x` and run, or `--appimage-extract-and-run` without FUSE); includes bundled `NXUnboundInstaller-v0.6.1.apk`.
- **Android Companion Installer:** `NXUnboundInstaller-v0.6.1.apk` — offline APK for installing `.nxpack` files on Android 10+ (API 29+) without ADB or USB debugging.
- Verify all downloads against `SHA256SUMS.txt`. Guides: [ADB-Free Install](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/ADB_FREE_INSTALL.md) · [Install Guide](https://github.com/ItsKorayYT/NXUnbound/blob/main/packaging/INSTALL.md).

## Licensing & Corresponding Source

Distributed under `GPL-3.0-only` with preserved upstream MIT and third-party notices ([LICENSE](https://github.com/ItsKorayYT/NXUnbound/blob/main/LICENSE), [THIRD_PARTY_NOTICES.md](https://github.com/ItsKorayYT/NXUnbound/blob/main/THIRD_PARTY_NOTICES.md)). Attached compliance assets: `nxunbound-v0.6.1-source.tar.gz`, `nxunbound-v0.6.1-windows-x64-third-party-source.zip`, `nxunbound-v0.6.1-linux-x64-third-party-source.zip`, platform `*-deps.txt`, `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and `SHA256SUMS.txt`.
