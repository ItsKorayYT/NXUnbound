# Installing NXUnbound

**NXUnbound** (*Native execution. Beyond boundaries.*) ports your own legally dumped Nintendo Switch games into standalone native Android apps. This bundle is self-contained—no Python or pip installation is required.

### What You Need
- **Desktop:** Windows x64, macOS Apple silicon (M1+), or Linux (x64/arm64, Ubuntu 24.04 / Debian 13+ glibc 2.39+) with ~30 GB free disk space.
- **Android Device:** ARM64 Android device with Vulkan 1.3 support—**ARM Mali** (stock non-root system driver supported in NXUnbound), **Qualcomm Adreno** (Snapdragon), or **Samsung Xclipse** (Exynos 2200+).
- **Your Own Game Files & Keys:** Game dump (`NSP`, `XCI`, `NSZ`, or `XCZ`) and `prod.keys` dumped from your own Switch. NXUnbound never ships or downloads game files, keys, or firmware.

---

## 1. Launch NXUnbound

- **Windows:** On Windows 10 or 11 x64, unzip `nxunbound-<version>-windows-x64.zip` and launch **`nxunbound.exe`**. Keep the `_internal` directory beside it. Install the system Visual C++ v14 x64 Redistributable if it is missing. [Microsoft Visual C++ Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/)
- **macOS (Apple silicon):** Unzip `nxunbound-<version>-macos-arm64.zip`, clear the quarantine attribute once, and launch:
  ```bash
  xattr -dr com.apple.quarantine ~/Downloads/nxunbound
  ~/Downloads/nxunbound/nxunbound
  ```
- **Linux (ZIP):** Unzip `nxunbound-<version>-linux-x64.zip` (or `arm64`) and run:
  ```bash
  cd ~/Downloads/nxunbound
  chmod +x nxunbound
  ./nxunbound
  ```
- **Linux (AppImage):** Download `nxunbound-<version>-linux-x64.AppImage` (or `arm64`), make it executable, and run:
  ```bash
  chmod +x ~/Downloads/nxunbound-*-linux-x64.AppImage
  ./nxunbound-*-linux-x64.AppImage
  ```
  If FUSE 3 is unavailable, run with `--appimage-extract-and-run`.

---

## 2. First-Run Setup (Setup & Tools Tab)

1. Click **Download Missing Tools** to fetch **Android NDK r27c**, **.NET SDK 10**, and **Android platform-tools (`adb`)** (~1 GB from Google and Microsoft under their respective licenses).
2. Browse to your own **`prod.keys`** (and optional console firmware folder for games that read system `.nca` data) and click **Save & Verify**.
3. Confirm the sidebar badge turns green (**✓ Toolchain Ready**).

---

## 3. Port & Install a Game (Port Game Tab)

1. Choose your game folder or merged `.nsp`/`.xci`/`.nsz`/`.xcz` dump. The inspection card displays the Title ID, detected updates/DLC, and compatibility status.
2. Adjust everyday options (`60 FPS target`, `Multithread replay`, `Touch-first game`) or expand **Advanced & Packaging Options** for custom package IDs, RomFS sharing, or custom Vulkan drivers.
3. Click **Port Game**. First builds take ~2–6 minutes on a fast SSD; rebuilds reuse unchanged stages.
4. Enable **USB debugging** on your Android device and click **Install on Device** (or check **Install when done** before porting).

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
- **Command-line access:** The bundled executable also exposes the full headless CLI:
  ```bash
  nxunbound.exe -m porter -h
  ```

---

## 5. License & Corresponding Source

**NXUnbound** and its binary bundles are distributed under **GPL-3.0-only** (`LICENSE`), preserving upstream MIT notices (`UPSTREAM_MIT_LICENSE` and `nxnative/LICENSE`) and all third-party licenses (`THIRD_PARTY_NOTICES.md`). See `CORRESPONDING_SOURCE.txt` inside this bundle for the exact Git commit, bundled Python dependency manifest (`BUILD_PYTHON_DEPS.txt`), and instructions for obtaining `nxunbound-<version>-source.tar.gz` or rebuilding from source.
