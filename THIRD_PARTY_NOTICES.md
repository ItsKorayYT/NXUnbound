# Third-Party Notices and Licensing Inventory

**NXUnbound** (an independent stock ARM Mali & Vulkan fork of `nx2android`) distributes our original contributions and the combined work as a whole under the **GNU General Public License v3.0 only (`GPL-3.0-only`)**; see [`LICENSE`](LICENSE).

All upstream code from `shirai91/nx2android` and `seedds/nxnative` retains its original **MIT License** copyright and permission notices (see [`nxnative/LICENSE`](nxnative/LICENSE)). All bundled and linked third-party components retain their original licenses and copyright notices listed below.

---

## 1. Upstream Projects & First-Party Android Bytecode

| Project | Path / Scope | License | Copyright / Upstream |
|---|---|---|---|
| `nx2android` | Root repo (`porter/`, `gui/`, `packaging/`, `devtools/`, `tests/`, `docs/`, `nxnative/dm/android/`) | MIT | `nx2android` contributors (`https://github.com/shirai91/nx2android`, baseline commit `f451c146`) |
| `nxnative` | `nxnative/` subtree and adapted code (`dm/host/`, `dm/gfx/`, `dm/tools/`, `dm/games/`, `scripts/`) | MIT | Copyright (c) 2026 seedds (`https://github.com/seedds/nxnative`); see [`nxnative/LICENSE`](nxnative/LICENSE) |
| `thehobbit85/nxnative` | Adapted cache/video helpers (`porter/product_cache.py`, `nxnative/dm/android/movie_avc.c`, `nxnative/dm/android/tools/shader_products.py`) | MIT | Adapted at commit `1f01e28c87da`; see [`nxnative/LICENSE`](nxnative/LICENSE) |
| NXUnbound Android Bootstrap & Installer | `nxnative/dm/android/java/org/nx2a/` (`bootstrap.dex`) and `android/installer/` (`NXUnboundInstaller-*.apk`) | GPL-3.0-only | First-party NXUnbound Java sources compiled exclusively against standard Android SDK framework APIs (zero third-party Android libraries bundled); full source and build scripts (`porter/android_dex.py`, `android/installer/build_installer.py`) are included in the repository and release source archive |

---

## 2. Vendored Third-Party Source Code (`nxnative/dm/third_party/` and inline)

| Component | Path | Version / Origin | License | License File | GPLv3 Compatibility |
|---|---|---|---|---|---|
| `bcdec` | `nxnative/dm/third_party/bcdec/` | 0.985 (`iOrange/bcdec` commit `80859ed`, minor ARM signed-char fix) | MIT OR Unlicense | [`nxnative/dm/third_party/bcdec/LICENSE`](nxnative/dm/third_party/bcdec/LICENSE) | Compatible (MIT) |
| `flip` | `nxnative/dm/third_party/flip/` | NVIDIA FLIP (`FLIP.h` + CLI tool) | BSD-3-Clause | [`nxnative/dm/third_party/flip/LICENSE`](nxnative/dm/third_party/flip/LICENSE) | Compatible |
| `stb_image.h` / `stb_image_write.h` | `nxnative/dm/third_party/flip/tool/` | v2.23 / v1.13 (`nothings/stb`, used only by FLIP CLI) | MIT OR Unlicense | Inline in source headers | Compatible (MIT) |
| `tinyexr.h` | `nxnative/dm/third_party/flip/tool/` | Syoyo Fujita + OpenEXR (ILM) (used only by FLIP CLI) | BSD-3-Clause | Inline in `tinyexr.h` | Compatible |
| `libadrenotools` & `linkernsbypass` | `nxnative/dm/third_party/libadrenotools/` | Billy Laws (`bylaws/libadrenotools`) | BSD-2-Clause | [`nxnative/dm/third_party/libadrenotools/LICENSE`](nxnative/dm/third_party/libadrenotools/LICENSE), [`lib/linkernsbypass/LICENSE`](nxnative/dm/third_party/libadrenotools/lib/linkernsbypass/LICENSE) | Compatible |
| `libvpx` (VP8/VP9 decoder subset) | `nxnative/dm/third_party/libvpx/` | v1.17.0 (commit `6df3ec3`, unmodified) | BSD-3-Clause + WebM Patent Grant | [`nxnative/dm/third_party/libvpx/LICENSE`](nxnative/dm/third_party/libvpx/LICENSE), [`PATENTS`](nxnative/dm/third_party/libvpx/PATENTS) | Compatible |
| `MacNativeGames` adaptations | `nxnative/dm/third_party/macnativegames/` + `nvn_mtl.m`, `dmsh_xlate/Program.cs`, `ryujinx/.../Optimizer.cs` | Adapted excerpts (`ly05010419/MacNativeGames`) | MIT | [`nxnative/dm/third_party/macnativegames/LICENSE`](nxnative/dm/third_party/macnativegames/LICENSE) | Compatible |
| `Ryujinx` shader translator subset | `nxnative/dm/third_party/ryujinx/` | v1.3.2 (`Ryujinx.Graphics.Shader`, `Ryujinx.Common`, `Spv.Generator`) with documented local patches | MIT | [`nxnative/dm/third_party/ryujinx/LICENSE.txt`](nxnative/dm/third_party/ryujinx/LICENSE.txt), [`src/Spv.Generator/LICENSE`](nxnative/dm/third_party/ryujinx/src/Spv.Generator/LICENSE) | Compatible |
| `stb_vorbis` | `nxnative/dm/third_party/stb_vorbis/` | v1.22 (`nothings/stb` commit `1ee679c`, local PR #60 residue fix) | MIT OR Public Domain | [`nxnative/dm/third_party/stb_vorbis/LICENSE`](nxnative/dm/third_party/stb_vorbis/LICENSE) | Compatible (MIT) |
| `Vulkan-Headers` | `nxnative/dm/third_party/vulkan-headers/` | v1.4.363 (Khronos Group, unmodified) | Apache-2.0 OR MIT | [`nxnative/dm/third_party/vulkan-headers/LICENSE.md`](nxnative/dm/third_party/vulkan-headers/LICENSE.md) | Compatible |
| `zstd` (single-file decompressor) | `nxnative/dm/third_party/zstd/` | v1.5.7 (`facebook/zstd`, unmodified amalgamation) | BSD-3-Clause (selected from BSD/GPLv2 dual) | [`nxnative/dm/third_party/zstd/LICENSE`](nxnative/dm/third_party/zstd/LICENSE) | Compatible (BSD-3-Clause) |
| Snapdragon Game Super Resolution 1.0 (`sgsr1`) | `nxnative/dm/android/shaders/sr.frag` | Qualcomm Innovation Center (`SnapdragonGameStudios/snapdragon-gsr`) | BSD-3-Clause | [`nxnative/dm/android/shaders/sgsr1.LICENSE`](nxnative/dm/android/shaders/sgsr1.LICENSE) | Compatible |
| `nvn.h` | `nxnative/dm/gfx/nvn/include/nvn.h` | Copyright (c) 2020 h1k421 (reconstructed ABI types/enums) | MIT | Inline header in `nvn.h` | Compatible (see legal audit for provenance note) |
| `deko3d` block-linear layout algorithm | `nxnative/dm/gfx/nvn/nvn_tex.c` | Ported from `deko3d` `source/dk_image.cpp`, Copyright (C) 2018-2020 fincs | Zlib | Inline attribution in `nvn_tex.c` | Compatible |

---

## 3. External Aggregate Font Asset (Not Compiled into `libdmhost.so`)

| Component | Path | Version / Origin | License | License Files | Packaging Boundary |
|---|---|---|---|---|---|
| `fusion-pixel-font` | `nxnative/dm/third_party/fusion-pixel-font/` | v2026.10.25 (`TakWolf/fusion-pixel-font`, 12 px proportional `zh_TW`, joining Ark Pixel, Cubic 11, and Galmuri) | SIL Open Font License 1.1 (`OFL-1.1`) | [`OFL.txt`](nxnative/dm/third_party/fusion-pixel-font/OFL.txt), [`LICENSES/ark-pixel/OFL.txt`](nxnative/dm/third_party/fusion-pixel-font/LICENSES/ark-pixel/OFL.txt), [`LICENSES/cubic-11/OFL.txt`](nxnative/dm/third_party/fusion-pixel-font/LICENSES/cubic-11/OFL.txt), [`LICENSES/galmuri/LICENSE.txt`](nxnative/dm/third_party/fusion-pixel-font/LICENSES/galmuri/LICENSE.txt) | **Separate external aggregate asset only.** Packaged into APKs as `assets/font/ui.bin` alongside all OFL license texts (`assets/font/OFL.txt` and `assets/font/LICENSES/*`). **Not** compiled into `libdmhost.so`. The compiled-in fallback font (`nxnative/dm/android/pixel_font_latin1.h`) is a clean-room `GPL-3.0-only` bitmap font generated by `nxnative/dm/tools/make_builtin_latin1_font.py`. |

---

## 4. Upstream Prebuilt .NET Translator Assemblies (`nxnative/dm/gfx/tools/dmsh_xlate_bin/`)

The upstream `nxnative` checkout contains a pinned macOS/iOS shader-translator build under `nxnative/dm/gfx/tools/dmsh_xlate_bin/`. The Windows bundle and source archive omit this inherited prebuilt directory. The Android porter compiles `dmsh_xlate` from the C# source in `nxnative/dm/gfx/tools/dmsh_xlate/` and `nxnative/dm/third_party/ryujinx/`. The inherited translator's `dmsh_xlate.deps.json` records these NuGet dependencies:

| Assembly / Package | Version | License | Upstream Source |
|---|---|---|---|
| `dmsh_xlate`, `Ryujinx.Common`, `Ryujinx.Graphics.Shader`, `Spv.Generator` | 1.0.0 | MIT | In-repo source (`nxnative/dm/gfx/tools/dmsh_xlate/` and `nxnative/dm/third_party/ryujinx/`) |
| `Gommon` | 2.8.1.2 | MIT | `https://github.com/GreemDev/Gommon` |
| `Humanizer` / `Humanizer.Core` (+ locale resource assemblies) | 3.0.10 | MIT | `https://github.com/Humanizr/Humanizer` |
| `Microsoft.IO.RecyclableMemoryStream` | 3.0.1 | MIT | `https://github.com/microsoft/Microsoft.IO.RecyclableMemoryStream` |
| `MsgPack.Cli` (`MsgPack.dll`) | 1.0.1 | Apache-2.0 | `https://github.com/msgpack/msgpack-cli` |
| `System.CodeDom` | 4.4.0 | MIT | `https://github.com/dotnet/runtime` |

---

## 5. Python Runtime, GUI, and Release Packaging Dependencies

Installed via `requirements.txt` (or bundled into binary releases by `packaging/build_bundle.py` and `packaging/build_appimage.py`). Exact pinned versions bundled in any binary release are recorded in `BUILD_PYTHON_DEPS.txt` inside the archive and `<bundle>-deps.txt` on the release page.

| Package | Role | License | GPLv3 Compatibility / Notes |
|---|---|---|---|
| CPython runtime | Python interpreter (bundled in PyInstaller releases) | PSF-2.0 | Compatible |
| `PySide6` / Qt for Python | Optional desktop GUI (`gui/`) | LGPL-3.0-only (and GPL-3.0-only option) | Compatible; users may relink/replace PySide6 per LGPLv3 §4 by running from source (`python -m gui`) or rebuilding with `packaging/build_bundle.py` |
| `capstone` | ARM64 disassembly for NSO rewriter | BSD-3-Clause | Compatible |
| `lz4` | LZ4 compression/decompression | BSD-3-Clause | Compatible |
| `Pillow` | Image processing (icons, overlays, tests) | MIT-CMU (HPND) | Compatible |
| `fontTools` | Font utilities (`devtools/make_shared_font.py`, glyph checks) | MIT | Compatible |
| `PyYAML` | YAML parsing (`porter/fpslocker.py`) | MIT | Compatible |
| `pycryptodome` | AES-CTR / cryptographic primitives for user-supplied dumps | BSD-2-Clause and Public Domain | Compatible |
| `backports.zstd` | Zstd decompression on Python < 3.14 | MIT / PSF-2.0 | Compatible |
| `PyInstaller` | Binary bundle packaging tool (`packaging/build_bundle.py`) | GPL-2.0-or-later with Bootloader Exception | Compatible; bootloader exception allows bundling GPLv3 apps |
| `ICU4C` (`libicudata/i18n/uc.so.73`) | Unicode library bundled by PySide6 Linux wheels (v73.2) | Unicode-DFS-2016 | Compatible; source and notice included in Linux third-party archive |
| `AppImage/type2-runtime` (`20251108`) & `appimagetool` (`1.9.1`) | Linux AppImage runtime & packaging (`packaging/build_appimage.py`) | MIT (runtime statically links `musl` MIT, `libfuse3` LGPL-2.1-only, `squashfuse` BSD-2-Clause, `zstd` BSD-3-Clause, `zlib` Zlib, `mimalloc` MIT) | Compatible; users may extract (`--appimage-extract`) and run directly or repack with a custom `--runtime-file` per LGPL-2.1 §6 |

---

## 6. External User-Downloaded Toolchains and Runtime Data (Never Bundled)

The repository and binary releases **never** ship these components. Users optionally install or download them directly from their makers under their respective terms:

* **Android NDK** (`r27c`) and **Android Platform-Tools** (`adb`) — Google Android SDK License (`https://developer.android.com/studio/terms`)
* **.NET SDK** (`10.0`) — Microsoft .NET MIT / third-party notices (`https://github.com/dotnet/core/blob/main/license-information-windows.txt`)
* **Microsoft Visual C++ v14 runtime** — The Windows build uses the system-installed x64 runtime. Microsoft distributes the runtime separately. [Microsoft Visual C++ Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/)
* **Linux Host Desktop Libraries** — The Linux x64 AppImage uses the target distribution's core system and display libraries (glibc 2.34+, libstdc++, X11/Wayland, OpenGL/EGL, GLib, DBus, FreeType, Fontconfig) rather than bundling host OS RPM/DEB packages.
* **FPSLocker-Warehouse** (`masagrator/FPSLocker-Warehouse`) — Optional user-initiated runtime download (`porter port --fps60`); no repository license; never committed to this repository or bundles.
* **User game files, `prod.keys`, and console firmware** — Never included, downloaded, or redistributed by this project.

---

## 7. GPLv3 & LGPL Corresponding Source Offer

Offer the exact `nxunbound-<version>-source.tar.gz` (attached to each release) alongside the matching pinned platform third-party source archive, free of charge. When a release uses the pinned **CPython 3.12.14 (`python-build-standalone 20260825`) + Qt 6.12.0 / PySide6 6.12.0** dependency set (verified via `BUILD_PYTHON_DEPS.txt` / `*-deps.txt`), the immutable third-party source archives are permanently hosted at the [`third-party-sources-20260825`](https://github.com/ItsKorayYT/NXUnbound/releases/tag/third-party-sources-20260825) compliance release rather than duplicated on every patch release:

- **`nxunbound-<version>-source.tar.gz`:** Exact Git source snapshot from the binary's release commit and its build scripts.
- **`nxunbound-third-party-sources-20260825-windows-x64.zip`** (or per-release `nxunbound-<version>-windows-x64-third-party-source.zip` when dependencies change): Pinned source releases for CPython 3.12.14, Qt 6.12.0, PySide6/Shiboken6 6.12.0, PyInstaller 6.22.3, all pinned Python packages (`packaging/windows-x64-requirements.txt`), `python-build-standalone 20260825`, and all native libraries linked into Windows CPython and Pillow (`packaging/windows-native-sources.json`), assembled by `packaging/collect_windows_sources.py` with verified URLs and SHA-256 digests.
- **`nxunbound-third-party-sources-20260825-linux-x64.zip`** (or per-release `nxunbound-<version>-linux-x64-third-party-source.zip` when dependencies change): Pinned source releases for CPython 3.12.14, Qt 6.12.0, PySide6/Shiboken6 6.12.0, PyInstaller 6.22.3, all pinned Python packages (`packaging/linux-x64-requirements.txt`), `python-build-standalone 20260825`, all Linux CPython and Pillow `pillow.libs` native libraries, Qt-bundled ICU 73.2, and `AppImage/type2-runtime 20251108` with its statically linked libraries (`libfuse3` 3.15.0, `squashfuse` 0.5.2, `musl` 1.2.5, `mimalloc` 2.1.7, `zstd` 1.5.7, `zlib` 1.3.2) (`packaging/linux-native-sources.json`), assembled by `packaging/collect_linux_sources.py` with verified URLs and SHA-256 digests.

[GNU GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html) · [Qt open source obligations](https://www.qt.io/development/open-source-lgpl-obligations)

Each binary bundle contains `LICENSE` (GPL-3.0-only), `UPSTREAM_MIT_LICENSE`, `THIRD_PARTY_NOTICES.md`, `CORRESPONDING_SOURCE.txt`, `BUILD_PYTHON_DEPS.txt`, and `licenses/` (including `Qt-LGPL-3.0.txt`, `PySide6-Shiboken6-LGPL-3.0-NOTICE.txt`, `CPython-LICENSE.txt`, platform Qt/native notices, `APPIMAGE_RUNTIME_LICENSE.txt` on Linux, and per-package license texts).

- **Modifying / replacing LGPL-3.0 Qt, PySide6, or Shiboken6:** Install your modified wheels in a Python 3.12 environment and run `python -m gui` from the source archive, or rebuild the portable bundle / AppImage via `packaging/build_bundle.py` (and `packaging/build_appimage.py` on Linux). You may reverse engineer the combined executable to debug your modifications to LGPL libraries.
- **Modifying / replacing LGPL-2.1 `libfuse3` in the Linux AppImage runtime:** Run `./nxunbound-*.AppImage --appimage-extract` to run `./squashfs-root/AppRun` directly or repack with `appimagetool --no-appstream --runtime-file <custom-runtime> squashfs-root <output.AppImage>`.
- To run the upstream Pillow Windows build recipe from its source archive, place `pillow-winbuild-versions.json` at `.github/dependencies.json` in the extracted Pillow source.
