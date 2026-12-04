# Installing NXUnbound

**NXUnbound** (*Native execution. Beyond boundaries.*) ports your own legally dumped Nintendo Switch games into standalone native Android apps. Release bundles are self-contained—no Python or `pip` installation is required.

### What You Need
- **Desktop (Prebuilt `v0.6.2` releases):**
  - **Windows x64:** Windows 10 or 11 (x64) with the [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/) and ~30 GB free disk space.
  - **Linux x64 (AppImage):** x86_64 Linux desktop with **glibc 2.34+** (e.g. Ubuntu 22.04+, Debian 12+, Fedora 35+, Arch Linux, AlmaLinux/RHEL 9+), standard system X11/Wayland graphics libraries (`libxcb-cursor0` on Ubuntu/Debian for X11 sessions), and ~30 GB free disk space.
  - **macOS (Apple silicon) / Linux arm64:** Build from source (`python -m pip install -r requirements.txt && python -m gui`).
- **Android Device:** ARM64 Android 10+ (API 29+) device with Vulkan 1.3 support. **ARM Mali-G1-Ultra MC12 (Dimensity 9500, stock Vulkan `54.1.0`, Android 16)** is currently the sole physically NXUnbound-verified reference device; other Mali GPUs (including Dimensity 7400 Ultra / Mali-G615 MC2), Adreno, and Xclipse devices are either untested by NXUnbound or rely on inherited upstream `nx2android` profiles.
- **ADB-Free Phone Installs (Optional Companion App):** Install **`NXUnboundInstaller-v0.6.2.apk`** on your Android phone to install `.nxpack` files directly on-device with no USB debugging, `adb`, root, or manual `Android/data` placement.
- **Your Own Game Files & Keys:** Game dump (`NSP`, `XCI`, `NSZ`, or `XCZ`) and `prod.keys` dumped from your own Switch. NXUnbound never ships or downloads game files, keys, or firmware.

---

## 1. Verify & Launch NXUnbound

Verify your download against `SHA256SUMS.txt` before running:
- **Windows (PowerShell):** `(Get-FileHash nxunbound-v0.6.2-windows-x64.zip).Hash`
- **Linux:** `sha256sum -c --ignore-missing SHA256SUMS.txt`

Then launch:
- **Windows (ZIP):** Unzip `nxunbound-<version>-windows-x64.zip` and launch **`nxunbound.exe`**. Keep the `_internal` directory beside it. Install the system [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/) if it is missing.
- **Linux (AppImage):** Download `nxunbound-<version>-linux-x64.AppImage`, make it executable, and run:
  ```bash
  chmod +x ~/Downloads/nxunbound-*-linux-x64.AppImage
  ./nxunbound-*-linux-x64.AppImage
  ```
  - If FUSE 2/3 is unavailable (or inside a container), run with `--appimage-extract-and-run`.
  - On Ubuntu/Debian X11 desktops, install `libxcb-cursor0` if Qt reports an `xcb` plugin load error.
  - If `adb` reports `no permissions` on Linux, install `android-udev` / `android-sdk-platform-tools-common` (or add a udev rule for your phone's USB vendor ID and reconnect the cable).
- **Linux (ZIP, if built locally):** Unzip `nxunbound-<version>-linux-x64.zip` and run:
  ```bash
  cd ~/Downloads/nxunbound
  chmod +x nxunbound
  ./nxunbound
  ```
- **macOS (Apple silicon, if built locally):** Unzip `nxunbound-<version>-macos-arm64.zip`, clear the quarantine attribute once, and launch:
  ```bash
  xattr -dr com.apple.quarantine ~/Downloads/nxunbound
  ~/Downloads/nxunbound/nxunbound
  ```

---

## 2. First-Run Setup (Setup & Tools Tab)

1. Click **Download Missing Tools** to fetch **Android NDK r27c**, **.NET SDK 10**, and **Android platform-tools (`adb`)** (~1 GB from Google and Microsoft under their respective licenses).
2. Browse to your own **`prod.keys`** (and optional console firmware folder for games that read system `.nca` data) and click **Save & Verify**.
3. Confirm the sidebar badge turns green (**✓ Toolchain Ready**).

---

## 3. Port & Install a Game (Port Game Tab)

1. Choose your game folder or merged `.nsp`/`.xci`/`.nsz`/`.xcz` dump. The inspection card displays the Title ID, detected updates/DLC, and compatibility status (clearly separating NXUnbound verification from inherited upstream profiles).
2. Choose your **Package format** (see [ADB-Free Install Guide](../docs/ADB_FREE_INSTALL.md)):
   - **NXPack (`.nxpack`)** *(Recommended for ADB-free installs)*: Single streamable ZIP64 file supporting games larger than 4 GB. Copy to your phone and open with **NXUnbound Installer (`NXUnboundInstaller-v0.6.0.apk`)** — no USB debugging or `adb` required.
   - **Standalone APK (`.apk`)**: Single self-contained APK for small games (`≤ 1.77 GiB`). Extracts automatically on first launch, using ~2× permanent device storage.
   - **Standard (APK + Data)**: Classic `<Game>.apk` + `<Game>-data/` layout for fast USB/ADB installation (`Install on Device` / `porter install`).
3. Review **Recommended Configuration** (or expand **Advanced & Packaging Options** for custom package IDs, RomFS sharing, custom Vulkan drivers, or flight recorder capture).
4. Click **Port Game**. First builds take ~2–6 minutes on a fast SSD; rebuilds reuse unchanged stages.
5. Transfer your `.nxpack` or `.apk` to your phone (ADB-free), or enable **USB debugging** and click **Install on Device** for Standard/Standalone builds.

### Reusing Existing RomFS or Portable SD Storage
- **Existing RomFS on device:** Enter the device folder path (e.g. `/sdcard/<dump>/romfs`) under **Advanced & Packaging Options → RomFS path**, or run:
  ```bash
  nxunbound.exe -m porter install "<Game>-data" --romfs-at /sdcard/<dump>/romfs
  ```
- **Portable SD card storage:** Enable **Store bulky RomFS data on portable SD card** (`--romfs-at sd`) to keep the APK in internal storage while placing bulky RomFS files on the SD card. Pass `--romfs-at app` to move RomFS back to internal storage.

---

## 4. Troubleshooting

- **`AllocateAddressRegion … refused (0x1803)` in device `log.txt`:** Rebuild with a higher **Extra address space** under **Advanced & Packaging Options** (`--alias-headroom 16` or `24`). Uses zero physical RAM and does not impact speed.
- **Touch controls blocking touch-only games:** Enable **Touch-first game** (`--touch`) or toggle **Show gamepad** off in the in-game pause menu.
- **Command-line access:** Both `nxunbound.exe` and the Linux `.AppImage` expose the full headless CLI:
  ```bash
  nxunbound.exe -m porter -h
  ./nxunbound-*-linux-x64.AppImage -m porter -h
  ```

---

## 5. License, Corresponding Source & LGPL Relinking

**NXUnbound** and its binary bundles are distributed under **GPL-3.0-only** (`LICENSE`), preserving upstream MIT notices (`UPSTREAM_MIT_LICENSE` and `nxnative/LICENSE`) and all third-party licenses (`THIRD_PARTY_NOTICES.md` and `licenses/`).

- See `CORRESPONDING_SOURCE.txt` inside the bundle for the exact Git commit, bundled Python dependency manifest (`BUILD_PYTHON_DEPS.txt`), and instructions for obtaining `nxunbound-<version>-source.tar.gz` and the platform third-party source archive (`nxunbound-<version>-windows-x64-third-party-source.zip` or `nxunbound-<version>-linux-x64-third-party-source.zip`).
- **Replacing LGPL-3.0 Qt/PySide6/Shiboken6:** Install your modified wheels in a Python 3.12 environment and run `python -m gui` from the source archive, or rebuild the portable bundle / AppImage via `packaging/build_bundle.py` (and `packaging/build_appimage.py` on Linux).
- **Replacing LGPL-2.1 `libfuse3` in the Linux AppImage runtime:** Extract the AppImage with `./nxunbound-*.AppImage --appimage-extract` and run `./squashfs-root/AppRun` directly, or repack with your custom runtime using `appimagetool --no-appstream --runtime-file <custom-runtime> squashfs-root <output.AppImage>`.
