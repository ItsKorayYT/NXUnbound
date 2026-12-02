<p align="center">
  <img alt="NXUnbound — Native execution. Beyond boundaries." src="docs/brand/banner-hero.png" width="100%">
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: GPL-3.0-only" src="https://img.shields.io/badge/License-GPL--3.0--only-8B5CF6?style=for-the-badge"></a>
  <img alt="Platform: Android ARM64" src="https://img.shields.io/badge/Android-ARM64%20%7C%20Vulkan%201.3-181826?style=for-the-badge&labelColor=0E0E15">
  <img alt="GPU Focus: Stock ARM Mali" src="https://img.shields.io/badge/GPU%20Focus-Stock%20ARM%20Mali%20%2B%20Adreno%20%2B%20Xclipse-181826?style=for-the-badge&labelColor=0E0E15">
  <img alt="Desktop: Windows · macOS · Linux" src="https://img.shields.io/badge/Desktop-Windows%20%C2%B7%20macOS%20%C2%B7%20Linux-181826?style=for-the-badge&labelColor=0E0E15">
</p>

<p align="center">
  <strong>Native execution. Beyond boundaries.</strong><br>
  Run your own Nintendo Switch ARM64 binaries natively on Android with low-overhead Vulkan 1.3 replay—engineered for stock ARM Mali GPUs while preserving Adreno and Xclipse support.
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="#performance-highlights">Benchmarks</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#games">Supported Games</a> ·
  <a href="#building-from-source">Build from Source</a> ·
  <a href="docs/ARCHITECTURE_SUMMARY.md">Architecture</a> ·
  <a href="#license">License</a>
</p>

---

## What is NXUnbound?

**NXUnbound** is an independent open-source fork built on top of [nx2android](https://github.com/shirai91/nx2android) (and upstream [nxnative](https://github.com/seedds/nxnative)). Rather than emulating a CPU at runtime, NXUnbound statically rewrites your legally dumped Switch game's ARM64 code, translates its NVN shaders to SPIR-V, and packages a standalone native Android APK + external data pack.

### How NXUnbound Differs from Stock `nx2android`

Upstream `nx2android` primarily targets GPUs with hardware BC-compressed textures (Qualcomm Adreno / Turnip and Samsung Xclipse). **NXUnbound** extends the engine into a high-performance, non-root, stock-driver runtime for **ARM Mali Vulkan 1.3** GPUs—without regressing Adreno or Xclipse behavior:

- **Stock ARM Mali Vulkan 1.3 Compatibility (Non-Root):** Clip-space depth range remapping (`-1..1 → 0..1`) without requiring `VK_EXT_depth_clip_control`, single-instance vertex divisor fallback, vertex SSBO `NonWritable` sanitization, and half-float vertex bitcast validation fixes—verified with **0 new Khronos Vulkan Validation Layer errors**.
- **GPU Compute BC1–BC5/BC7 Texture Decoder (`bc_dec.comp`):** Decodes Switch block-compressed textures bit-exactly on the GPU into AFBC-optimal device-local images (`4–8×` lower staging bandwidth, **`74.4×` faster** than CPU decoding).
- **Low-Overhead Tile-Based Replay Pipeline:** Eliminates mid-pass tile flushes, coalesces redundant barriers, uses `VK_KHR_load_store_op_none` on read-only depth passes, retains safe same-RT UI passes, and introduces a general-purpose **adaptive pipelined early GPU submission** controller (`DM_VK_EARLY_KICK=auto`).
- **Coherency & Pacing Stability:** O(1) dirty-page tracking with host command shadow + write-combined AHardwareBuffer pools (`pools_sync` reduced `-99%`), low-contention single-queue Mali CSF submission (`DM_VK_PRESENT_QUEUE=0` default, with optional dedicated present queue via timeline semaphores), display-refresh-locked pacing, median-of-5 GPU duration estimation, and thermally-guarded adaptive ADPF scheduling (`52%` heavy / `72%` moderate).
- **Fast Native Loading Pipeline:** Persistent 4-worker thread pool, lockless SPIR-V module creation, cache-aware parallel pipeline prewarm, and async deferred frees—matching or beating original console loading times.
- **Opt-In Rolling Flight Recorder (`DM_VK_RECORDER=1`):** Zero-cost when off; captures a 256-frame RAM ring buffer and dumps drop-window forensics on a background thread with zero critical-path disk I/O.
- **Cohesive Desktop & Android UX:** Dark-first obsidian/violet desktop studio UI (sidebar navigation, collapsible advanced options, searchable game library, save manager, and sanitized diagnostics export) and a matching zero-overhead Android pause menu & frametime HUD.

---

## Performance Highlights

Measured on our **sole NXUnbound-verified physical ARM Mali device** (**MediaTek Dimensity 9500 / ARM Mali-G1-Ultra MC12**, stock ARM Vulkan driver `54.1.0`, Android 16, `120.19 Hz` panel, Standard Android Game Mode, non-root) running *Kirby's Return to Dream Land Deluxe* `1.0.0` at **`1920×1080` Docked** with all diagnostics off unless noted. Other Mali GPUs (including Dimensity 7400 Ultra / Mali-G615 MC2), Adreno, and Xclipse devices have **not** been physically verified by NXUnbound; upstream `nx2android` results are kept separate (full methodology, A/B tables, and untested hardware boundaries in [docs/MALI_DEVELOPMENT.md](docs/MALI_DEVELOPMENT.md) and [docs/TESTED_DEVICES.md](docs/TESTED_DEVICES.md)):

| Metric | Phase 1 Baseline | Phase 3 (`mali-phase3-checkpoint`) | Phase 4 (`mali-phase4-checkpoint`) | **RC1 Mali CSF (`6e0bb95`)** | Improvement |
|---|---:|---:|---:|---:|---:|
| **Sustained Stage 1-1 FPS (1080p Docked)** | `47.7–48.9 FPS` | `59.77 FPS` | `59.51–60.00 FPS` | **`59.98 FPS`** (`−52%` drops: `123 → 59`, `0` `GPU_BUSY` / `0` `PRESENT_STALL`) | **Locked 60 FPS** |
| **Planet Popstar World Map (1080p Docked)** | — | — | `48.3 FPS` (`p95 35.4 ms`) | **`57.6–58.6 FPS` sustained** (`59.89 FPS` controlled, `p95 19.1 ms`) | **`+9.3–11.6 FPS`, p95 `−46%`** |
| **Cookie Country Hub (1080p Docked)** | `52.38 FPS` | — | — | **`60.0 FPS`** | **Locked 60 FPS** |
| **GPU Busy Time (p50)** | `14.08 ms` (span) | `13.95 ms` | **`10.64 ms`** (`6.03 ms` headroom) | Single-queue CSF + adaptive `52%`/`72%` ADPF | **`−3.31 ms` (`2.2×` headroom vs P3)** |
| **BC Texture Decode (Full Run)** | `1,520.5 ms` (CPU 1T) | `775.6 ms` (CPU 4T) | **`10.42 ms` (GPU Compute)** | **`10.42 ms` (GPU Compute)** | **`74.4×` faster vs P3** |
| **Boot → Frame 1 (Warm)** | `3.20 s` | `1.98–2.16 s` | **`~2.0 s`** | **`~2.0 s`** | **`−38.3%`** (`2.2–3.3×` faster than Switch) |
| **Real-World Manual Gameplay (13.7m, 49.4k frames)** | — | `83.6` >25ms drops/10k | **`51.0` >25ms drops/10k** (`100%` of 163 5s windows `p95 ≤ 16.65 ms`) | Retained + single-queue CSF & adaptive ADPF | **`−39.0%` stutters, `−41.9%` freezes** |
| **Thermal Status (Sustained Play)** | Status 0 | Status 0 (`27.2°C`) | **Status 0 (`24.8–30.6°C`)** | **Status 0** | **Zero throttling** |

---

## Screenshots

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/desktop-port.png" alt="NXUnbound Desktop — Port Game"><br>
      <sub><strong>Desktop · Port Game</strong> — Clean 3-step workflow, collapsible advanced options, side-by-side stages & live log</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/desktop-setup.png" alt="NXUnbound Desktop — Setup & Tools"><br>
      <sub><strong>Desktop · Setup &amp; Tools</strong> — One-click NDK/.NET/adb download &amp; toolchain health checks</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/desktop-games.png" alt="NXUnbound Desktop — Game Library"><br>
      <sub><strong>Desktop · Game Library</strong> — Instant search and status filtering across 66+ Android profiles</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/android-overlay-preview.png" alt="NXUnbound Android Pause Menu & FPS HUD"><br>
      <sub><strong>Android · In-Game Pause Menu &amp; HUD</strong> — Unified dark/violet overlay, frametime graph, and REC indicator (zero gameplay overhead)</sub>
    </td>
  </tr>
</table>

---

## Quick Start

### For Players (Desktop App — No Programming Required)

1. Download the **Windows x64 ZIP** or **Linux x64 AppImage** from the [Releases](https://github.com/ItsKorayYT/NXUnbound/releases) page and verify its SHA-256 against `SHA256SUMS.txt`. On Windows 10/11 x64, extract the entire ZIP (keeping `_internal` beside `nxunbound.exe`) and install the Microsoft Visual C++ v14 x64 Redistributable if missing. On Linux x64 (glibc 2.34+, e.g. Ubuntu 22.04+, Debian 12+, Fedora 35+, Arch Linux, AlmaLinux/RHEL 9+), mark the AppImage executable (`chmod +x`) and launch it (or use `--appimage-extract-and-run` without FUSE). [Install guide](packaging/INSTALL.md) · [Beta release notes](docs/RELEASE_NOTES.md)
2. **Setup & Tools tab:** Click **Download Missing Tools** to fetch Android NDK r27c, .NET SDK 10, and Android platform-tools (~1 GB from Google and Microsoft), then set the path to your own Switch **`prod.keys`**.
3. **Port Game tab:** Select your game dump folder (or merged `.nsp` / `.xci` / `.nsz` / `.xcz`), review the detected compatibility status, and click **Port Game**.
4. **Install:** Enable **Install when done** with USB debugging active, or click **Install on Device** after the build completes.

The **Recommended Configuration** panel uses the selected Android device and game profile. Choose **Recommended**, **Performance**, or **Battery Saver** for automatic settings. **Apply Recommended Settings** copies the preview into the advanced controls. Editing a runtime control switches to **Custom**. Settings in a new data pack apply on first install. Android retains your existing in-game preferences when you update a port.

Generated Android apps use the game's launcher artwork from your dump when available. Android updates retain existing saves when the package ID and signing key match. Back up your signing key and export important saves with **Save Manager**. Use a different package ID to try a build signed with a different key alongside your existing installation.

Click a title in **Game Library** to see NXUnbound results, inherited upstream tests and known issues. You can export the public compatibility evidence as JSON or Markdown.

**Check for Updates** uses the official `ItsKorayYT/NXUnbound` repository. Choose Stable or Prerelease in **Setup & Tools**, read the release notes, and download the SHA-256-verified archive. Extract it into a new folder and open NXUnbound there. The desktop user-data folder and Android saves stay in place.

### Key Everyday Options
- **Touch-first games (`--touch`):** Starts with the on-screen gamepad hidden; toggle it back anytime in the pause menu.
- **60 FPS (`--fps60`):** Applies the profile's 60 FPS cap or fetches the community FPSLocker-Warehouse config for your build.
- **No menu button (`--no-menu-button`):** Hides the floating menu pill; open the pause menu with Back or a controller's Home/Menu key.
- **Shared RomFS (`--romfs-at`):** Reuse an existing RomFS folder already on your device or place bulky RomFS data on portable SD storage (`--romfs-at sd`).
- **CJK System Fonts (`--shared-font <font.ttf>`):** Supply a static TrueType font with Latin + CJK glyphs if a title renders `???` (`devtools/make_shared_font.py` can merge phone fonts via ADB).
- **Console System Data (`--firmware <folder>`):** Supply your console's `.nca` system content folder (`NAND SYSTEM Contents/registered`) for titles requiring firmware data (e.g. MiiModel or shared font titles).
- **Save Manager:** Export and import standard Switch-layout save folders via the in-game pause menu (**Game → Export/Import save**) or the desktop **Save Manager** tab.

---

## Building from Source

Requires **Python 3.11+**, **Android NDK r27c**, **.NET SDK 10**, and **Android platform-tools** (`adb`):

```bash
git clone https://github.com/ItsKorayYT/NXUnbound.git
cd NXUnbound
python -m pip install -r requirements.txt
python -m porter tools --download
```

Launch the desktop app or run the headless CLI directly:

```bash
# Launch NXUnbound desktop GUI
python -m gui

# Or port from the command line
python -m porter doctor
python -m porter port "/path/to/game-folder" -k "/path/to/prod.keys" --install
```

Run the test suite and architecture checks:

```bash
python -m unittest discover tests
python tests/arch_rules.py
python docs/gen_tables.py --check
```

For full developer workflows, NDK cross-compilation, shader validation, and release bundling, see [docs/DEVELOPMENT_GUIDE.md](docs/DEVELOPMENT_GUIDE.md) and [docs/MALI_DEVELOPMENT.md](docs/MALI_DEVELOPMENT.md).

---

## Games

These games have verified Android profiles in NXUnbound. Click any title for its profile page (status, tested version, frame rate, devices, options, and known quirks). For GPU backend details and Mali-verified runs, see [docs/COMPATIBILITY_MATRIX.md](docs/COMPATIBILITY_MATRIX.md) and [docs/TESTED_DEVICES.md](docs/TESTED_DEVICES.md).

<!-- games table: made by docs/gen_tables.py from the readme_* rows of each android.tsv; edit those, not this table -->
| | | |
|:---:|:---:|:---:|
| [13 Sentinels: Aegis Rim](nxnative/dm/games/01003FC01670C000/README.md) | [13 Sentinels: Aegis Rim (Asia)](nxnative/dm/games/01008D7016438000/README.md) | [Advance Wars 1+2: Re-Boot Camp](nxnative/dm/games/0100300012F2A000/README.md) |
| [Animal Crossing: New Horizons](nxnative/dm/games/01006F8002326000/README.md) | [Apollo Justice: Ace Attorney Trilogy](nxnative/dm/games/010020D01B890000/README.md) | [Blasphemous 2](nxnative/dm/games/010040801A4C8000/README.md) |
| [Captain Toad: Treasure Tracker](nxnative/dm/games/01009BF0072D4000/README.md) | [Cardfight!! Vanguard Dear Days 2](nxnative/dm/games/0100B6F01DAF6000/README.md) | [Castlevania: Belmont's Curse](nxnative/dm/games/0100BA4026E94000/README.md) |
| [Celeste](nxnative/dm/games/01002B30028F6000/README.md) | [Dark Souls: Remastered](nxnative/dm/games/01004AB00A260000/README.md) | [Digimon Story: Time Stranger](nxnative/dm/games/010062E01FE0C000/README.md) |
| [Disco Elysium - The Final Cut](nxnative/dm/games/01006C5015E84000/README.md) | [Divinity: Original Sin 2 - Definitive Edition](nxnative/dm/games/010027400CDC6000/README.md) | [Donkey Kong Country Returns HD](nxnative/dm/games/01009D901BC56000/README.md) |
| [DRAGON QUEST VII Reimagined](nxnative/dm/games/0100505021440000/README.md) | [DRAGON QUEST XI S: Echoes of an Elusive Age – Definitive Edition](nxnative/dm/games/01006C300E9F0000/README.md) | [Final Fantasy Resonance](nxnative/dm/games/0100606026F12000/README.md) |
| [Fire Emblem Engage](nxnative/dm/games/0100A6301214E000/README.md) | [Fire Emblem: Three Houses](nxnative/dm/games/010055D009F78000/README.md) | [FM24 Touch](nxnative/dm/games/01008B101B87A000/README.md) |
| [Football Manager 26 Touch](nxnative/dm/games/0100D4A023450000/README.md) | [Graveyard Keeper 2](nxnative/dm/games/0100005027A18000/README.md) | [Hades II](nxnative/dm/games/0100A00019DE0000/README.md) |
| [Hollow Knight: Silksong](nxnative/dm/games/010013C00E930000/README.md) | [Kirby and the Forgotten Land](nxnative/dm/games/01004D300C5AE000/README.md) | [Kirby's Return to Dream Land Deluxe](nxnative/dm/games/01006B601380E000/README.md) |
| [Layton's Mystery Journey: Katrielle and the Millionaires' Conspiracy DX+](nxnative/dm/games/0100FDB00AA80000/README.md) | [Lonely Mountains: Downhill](nxnative/dm/games/0100A0C00E0DE000/README.md) | [Luigi's Mansion 3](nxnative/dm/games/0100DCA0064A6000/README.md) |
| [Mario vs. Donkey Kong](nxnative/dm/games/0100B99019412000/README.md) | [Mega Man Battle Network Legacy Collection Vol. 1](nxnative/dm/games/010038E016264000/README.md) | [Mega Man Battle Network Legacy Collection Vol. 2](nxnative/dm/games/0100734016266000/README.md) |
| [Metroid Dread](nxnative/dm/games/010093801237C000/README.md) | [NEO: The World Ends with You](nxnative/dm/games/010043B013C5C000/README.md) | [NOBUNAGA'S AMBITION: Shinsei](nxnative/dm/games/01007AB012872000/README.md) |
| [OCTOPATH TRAVELER 0](nxnative/dm/games/01005270232F2000/README.md) | [OCTOPATH TRAVELER 0 (Chinese release)](nxnative/dm/games/01001300232F4000/README.md) | [Paper Mario: The Origami King](nxnative/dm/games/0100A3900C3E2000/README.md) |
| [Paper Mario: The Thousand-Year Door](nxnative/dm/games/0100ECD018EBE000/README.md) | [Picross S+](nxnative/dm/games/0100D7B01AE58000/README.md) | [Pokémon Brilliant Diamond](nxnative/dm/games/0100000011D90000/README.md) |
| [Pokémon Legends: Arceus](nxnative/dm/games/01001F5010DFA000/README.md) | [Pokémon Legends: Z-A](nxnative/dm/games/0100F43008C44000/README.md) | [Pokémon Mystery Dungeon Rescue Team DX](nxnative/dm/games/01003D200BAA2000/README.md) |
| [Pokémon Scarlet](nxnative/dm/games/0100A3D008C5C000/README.md) | [Pokémon Shield](nxnative/dm/games/01008DB008C2C000/README.md) | [Pokémon Sword](nxnative/dm/games/0100ABF008968000/README.md) |
| [Pokémon Violet](nxnative/dm/games/01008F6008C5E000/README.md) | [Rhythm Heaven Groove](nxnative/dm/games/0100D9F01D474000/README.md) | [ROMANCE OF THE THREE KINGDOMS XIV](nxnative/dm/games/0100CD4012DCA000/README.md) |
| [Rune Factory 3 Special](nxnative/dm/games/0100E000191B4000/README.md) | [Rune Factory 5](nxnative/dm/games/01002F7013224000/README.md) | [Rune Factory: Guardians of Azuma](nxnative/dm/games/01003AF0200B0000/README.md) |
| [South Park: The Stick of Truth](nxnative/dm/games/010043600B6A6000/README.md) | [STAR OCEAN First Departure R](nxnative/dm/games/0100EBF00E702000/README.md) | [Super Mario 3D World + Bowser's Fury](nxnative/dm/games/010028600EBDA000/README.md) |
| [Super Mario Bros. Wonder](nxnative/dm/games/010015100B514000/README.md) | [Super Mario Odyssey](nxnative/dm/games/0100000000010000/README.md) | [Super Robot Wars 30](nxnative/dm/games/0100ECB0129BE000/README.md) |
| [Tales of Berseria Remastered](nxnative/dm/games/01003FD01F22E000/README.md) | [Tales of Eternia Remastered](nxnative/dm/games/010006E0230AC000/README.md) | [The Binding of Isaac: Afterbirth+](nxnative/dm/games/010021C000B6A000/README.md) |
| [The Great Ace Attorney Chronicles](nxnative/dm/games/0100D7F00FAAA000/README.md) | [The Legend of Zelda: Breath of the Wild](nxnative/dm/games/01007EF00011E000/README.md) | [The Legend of Zelda: Echoes of Wisdom](nxnative/dm/games/01008CF01BAAC000/README.md) |
| [The Legend of Zelda: Link's Awakening](nxnative/dm/games/01006BB00C6F0000/README.md) | [The Legend of Zelda: Tears of the Kingdom](nxnative/dm/games/0100F2C0115B6000/README.md) | [The World Ends with You -Final Remix-](nxnative/dm/games/0100C1500B82E000/README.md) |
| [Tomodachi Life: Living the Dream](nxnative/dm/games/010051F0207B2000/README.md) | [Toy Story 3 Complete Edition](nxnative/dm/games/01001DC025BC4000/README.md) | [Ultra Kaiju Monster Rancher](nxnative/dm/games/01008E0019388000/README.md) |
| [UNDER NIGHT IN-BIRTH Exe:Late[cl-r]](nxnative/dm/games/010038C00EC34000/README.md) | [UNDER NIGHT IN-BIRTH II Sys:Celes](nxnative/dm/games/0100BD401D18A000/README.md) | [Unicorn Overlord](nxnative/dm/games/010069401ADB8000/README.md) |
| [Unpacking](nxnative/dm/games/0100701015846000/README.md) | [Untitled Goose Game](nxnative/dm/games/010082400BCC6000/README.md) | [Viractal: Will You Trust Your Party?](nxnative/dm/games/0100FD501F95A000/README.md) |
| [Xenoblade Chronicles 3](nxnative/dm/games/010074F013262000/README.md) | [Xenoblade Chronicles: Definitive Edition](nxnative/dm/games/0100FF500E34A000/README.md) | [ŌKAMI HD](nxnative/dm/games/0100276009872000/README.md) |
<!-- end of the games table -->

See [docs/PORT_CHECKLIST.md](docs/PORT_CHECKLIST.md) for the broader porting backlog.

---

## Roadmap

- **Current Focus:** Stabilizing stock ARM Mali Vulkan 1.3 performance across more Mali generations (G715, G720, G925, G1-Ultra) and expanding verified multi-game coverage.
- **Near-Term:** Extending GPU compute BC decoding (`BC6H`), validating additional non-Adreno GPUs (Samsung Xclipse, Imagination PowerVR), and exposing opt-in flight-recorder inspection tools in the desktop UI.
- **Long-Term:** Continuing low-overhead Vulkan replay improvements that benefit all mobile GPUs equally while keeping core architecture clean and profile-driven.

---

## Contributing & Reporting Issues

We welcome bug reports, verified hardware compatibility reports, and well-tested pull requests!
- Read [CONTRIBUTING.md](CONTRIBUTING.md) and our [Code of Conduct](CODE_OF_CONDUCT.md) before opening a PR.
- Report issues or submit verified device metrics using our [GitHub Issue Templates](.github/ISSUE_TEMPLATE/bug_report.yml).
- See [docs/BRAND_GUIDE.md](docs/BRAND_GUIDE.md) for logo, color, and UI style conventions.

---

## Credits & Upstream Attribution

NXUnbound stands on the shoulders of outstanding open-source work:
- **[shirai91/nx2android](https://github.com/shirai91/nx2android)** — Upstream Android port, desktop porter pipeline, Vulkan backend foundation, and game profiles (MIT License).
- **[seedds/nxnative](https://github.com/seedds/nxnative)** — Original Horizon HLE host, ARM64 rewriter, and NVN execution layer (MIT License).
- **[thehobbit85/nxnative](https://github.com/thehobbit85/nxnative)** — Adapted shader product cache and video helpers (MIT License).
- **Third-Party Libraries** — Ryujinx shader translator subset, `bcdec`, `libadrenotools`, `libvpx`, `zstd`, `stb_vorbis`, `sgsr1`, `Vulkan-Headers`, `PySide6`, and more, fully inventoried in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

---

## Legal Disclaimer & Boundaries

NXUnbound decrypts **user-supplied** Switch game dumps locally using **user-supplied** `prod.keys` dumped from your own console.
- **Zero copyrighted game assets, keys, firmware, or generated APKs** are included in or downloaded by this repository or its releases.
- Never share `prod.keys`, console firmware, game dumps, or generated APKs in issues, pull requests, or third-party channels.
- Users are solely responsible for complying with applicable local laws regarding backups and interoperability. Nintendo is a registered trademark of Nintendo Co., Ltd.; NXUnbound is an independent open-source project not affiliated with or endorsed by Nintendo, ARM, Qualcomm, or Google.

---

## License

Our original contributions in **NXUnbound** and the combined work as a whole are licensed under the **GNU General Public License v3.0 only (`GPL-3.0-only`)** — see [LICENSE](LICENSE).

Upstream portions inherited from [shirai91/nx2android](https://github.com/shirai91/nx2android) and [seedds/nxnative](https://github.com/seedds/nxnative) retain their original **MIT License** copyright and permission notices (see [nxnative/LICENSE](nxnative/LICENSE)). All third-party components retain their original licenses as documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Full licensing provenance and open legal/hosting considerations are documented transparently in [docs/LICENSING_AND_LEGAL_AUDIT.md](docs/LICENSING_AND_LEGAL_AUDIT.md).

The Windows x64 and Linux x64 beta releases include license texts, dependency manifests, the matching NXUnbound source archive (`nxunbound-<version>-source.tar.gz`), and platform-specific third-party source archives (`nxunbound-<version>-windows-x64-third-party-source.zip` and `nxunbound-<version>-linux-x64-third-party-source.zip`). [Third-party notices](THIRD_PARTY_NOTICES.md) · [Upstream provenance](docs/UPSTREAM_PROVENANCE.md)
