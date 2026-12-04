# NXUnbound v0.6.2

Performance and release-engineering update that makes the desktop app launch dramatically faster and streamlines future releases. The Android native C/Vulkan runtime, Mali optimizations, NXPack format, and game profiles remain unchanged from `v0.6.0`.

## Changes

- **Much faster desktop app startup (`gui/app.py`, `packaging/nx2android.py`):**
  - Builds only the active **Build a game** tab at launch and lazily initializes **Setup and tools**, **Game library**, **Save manager**, and **Diagnostics** on first visit.
  - Removes all 5 synchronous startup subprocesses before first paint: toolchain checks run off the UI thread in-process (caching results for Setup & Tools) and ADB device discovery runs after the window is visible.
  - Defers modal dialog imports (`gui.dialogs`) and skips `multiprocessing`/`runpy` imports on normal desktop launches.
- **Streamlined releases (`packaging/build_bundle.py`, `packaging/publish_release.py`, `.github/workflows/release*.yml`):**
  - References the permanent [`third-party-sources-20260825`](https://github.com/ItsKorayYT/NXUnbound/releases/tag/third-party-sources-20260825) compliance release for unchanged CPython 3.12.14 / Qt 6.12.0 third-party source archives, plus adds cached cloud release workflows and resumable release uploads.
- Added GUI lazy-tab & startup-probe regression tests (`tests/test_gui_inspect.py`) and compliance notice tests (`tests/test_licensing_packaging.py`).

## Downloads

- **Windows x64:** `nxunbound-v0.6.2-windows-x64.zip` — extract the full archive (keep `_internal` next to `nxunbound.exe`); includes bundled `NXUnboundInstaller-v0.6.2.apk`; requires the [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/).
- **Linux x64:** `nxunbound-v0.6.2-linux-x64.AppImage` — requires x86_64 Linux with `glibc 2.34+` (`chmod +x` and run, or `--appimage-extract-and-run` without FUSE); includes bundled `NXUnboundInstaller-v0.6.2.apk`.
- **Android Companion Installer:** `NXUnboundInstaller-v0.6.2.apk` — offline APK for installing `.nxpack` files on Android 10+ (API 29+) without ADB or USB debugging.
- Verify all downloads against `SHA256SUMS.txt`. Guides: [ADB-Free Install](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/ADB_FREE_INSTALL.md) · [Install Guide](https://github.com/ItsKorayYT/NXUnbound/blob/main/packaging/INSTALL.md).

## Licensing & Corresponding Source

Distributed under `GPL-3.0-only` with preserved upstream MIT and third-party notices ([LICENSE](https://github.com/ItsKorayYT/NXUnbound/blob/main/LICENSE), [THIRD_PARTY_NOTICES.md](https://github.com/ItsKorayYT/NXUnbound/blob/main/THIRD_PARTY_NOTICES.md)). Attached compliance assets: `nxunbound-v0.6.2-source.tar.gz`, platform `*-deps.txt`, `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and `SHA256SUMS.txt`. Matching pinned CPython 3.12.14 / Qt 6.12.0 third-party source archives (`nxunbound-third-party-sources-20260825-windows-x64.zip`, `nxunbound-third-party-sources-20260825-linux-x64.zip`) are permanently hosted at [`third-party-sources-20260825`](https://github.com/ItsKorayYT/NXUnbound/releases/tag/third-party-sources-20260825).
