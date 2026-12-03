<p align="center">
  <img alt="NXUnbound — Native execution. Beyond boundaries." src="docs/brand/banner-hero.png" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ItsKorayYT/NXUnbound/releases/tag/v0.6.0"><img alt="Release: v0.6.0" src="https://img.shields.io/badge/Release-v0.6.0-8B5CF6?style=for-the-badge"></a>
  <a href="LICENSE"><img alt="License: GPL-3.0-only" src="https://img.shields.io/badge/License-GPL--3.0--only-181826?style=for-the-badge&labelColor=0E0E15"></a>
  <img alt="Target: Android ARM64 Vulkan 1.3" src="https://img.shields.io/badge/Android-ARM64%20%C2%B7%20Vulkan%201.3-181826?style=for-the-badge&labelColor=0E0E15">
  <img alt="Desktop: Windows and Linux" src="https://img.shields.io/badge/Desktop-Windows%20%C2%B7%20Linux-181826?style=for-the-badge&labelColor=0E0E15">
</p>

<p align="center">
  Statically rewrites your own legally dumped Nintendo Switch games into standalone native Android apps with Vulkan 1.3 replay.<br>
  An independent fork of <a href="https://github.com/shirai91/nx2android">nx2android</a> focused on non-root stock ARM Mali compatibility, performance, and ADB-free Android installation while preserving Adreno and Xclipse support.
</p>

<p align="center">
  <a href="https://github.com/ItsKorayYT/NXUnbound/releases/tag/v0.6.0"><strong>Download v0.6.0</strong></a> ·
  <a href="docs/ADB_FREE_INSTALL.md"><strong>ADB-Free Install</strong></a> ·
  <a href="docs/COMPATIBILITY_MATRIX.md"><strong>Compatibility Matrix</strong></a> ·
  <a href="docs/TESTED_DEVICES.md">Tested Devices</a> ·
  <a href="packaging/INSTALL.md">Install Guide</a> ·
  <a href="docs/ARCHITECTURE_SUMMARY.md">Documentation</a>
</p>

## Key Features

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>Native ARM64 Execution</strong><br>
      Rewrites Switch binaries ahead of time and translates NVN shaders to SPIR-V into native Android packages.
    </td>
    <td width="50%" valign="top">
      <strong>ADB-Free Installation</strong><br>
      Package large games as streamable <code>.nxpack</code> archives (with the offline Android Installer), Standalone APKs for small titles, or standard USB/ADB builds.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Stock ARM Mali Vulkan 1.3</strong><br>
      Non-root depth-range remapping, GPU compute BC1–BC5/BC7 texture decoding, and low-contention single-queue Mali CSF submission.
    </td>
    <td width="50%" valign="top">
      <strong>Hardware-Aware Presets</strong><br>
      Inspects your connected Android GPU and Vulkan driver to suggest Recommended, Performance, or Battery Saver profiles.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <strong>Desktop Studio &amp; Save Manager</strong><br>
      PySide6 GUI and headless CLI for toolchain setup, game porting, verified updates, separated compatibility evidence, and Switch-layout save backup.
    </td>
    <td width="50%" valign="top">
      <strong>Minimal Android Overlay &amp; Diagnostics</strong><br>
      Unified pause menu, touch layout editor, frametime HUD, and an opt-in flight recorder (<code>DM_VK_RECORDER=1</code>) with sanitized export.
    </td>
  </tr>
</table>

## Verified Performance

Measured on the sole physically NXUnbound-verified reference device (MediaTek Dimensity 9500, ARM Mali-G1-Ultra MC12, stock non-root ARM Vulkan `54.1.0`, Android 16, `120.19 Hz` display) running *Kirby's Return to Dream Land Deluxe* `1.0.0` at `1920×1080` Docked:

| Metric | Stock Mali Baseline | Current (`6e0bb95`) |
|---|---:|---:|
| Stage 1-1 gameplay | `47.7–48.9 FPS` | `59.98 FPS` (`−52%` drops) |
| Planet Popstar World Map | `48.3 FPS` (`p95 35.4 ms`) | `57.6–58.6 FPS` (`p95 19.1 ms`) |
| BC texture decode (full run) | `1,520.5 ms` (CPU) | `10.42 ms` (GPU compute) |
| Warm boot to Frame 1 | `3.20 s` | `~2.0 s` (Thermal Status 0) |

Other ARM Mali GPUs (including Dimensity 7400 Ultra / Mali-G615 MC2), Qualcomm Adreno, Samsung Xclipse, and PowerVR devices have not been physically verified by NXUnbound. Full Phase 1–4 methodology, extended gameplay metrics, and hardware boundaries are documented in [Tested Devices](docs/TESTED_DEVICES.md) and [Mali Development](docs/MALI_DEVELOPMENT.md).

## Desktop App

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/desktop-port.png" alt="NXUnbound Desktop — Port Game"><br>
      <sub>Port workflow, hardware-aware presets, and live build log</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/desktop-games.png" alt="NXUnbound Desktop — Game Library"><br>
      <sub>Game Library with separated NXUnbound and upstream evidence</sub>
    </td>
  </tr>
</table>

## Getting Started

1. Download the Windows x64 ZIP or Linux x64 AppImage (and optional `NXUnboundInstaller-v0.6.0.apk` for ADB-free phone installs) from [Releases](https://github.com/ItsKorayYT/NXUnbound/releases/tag/v0.6.0) and verify against `SHA256SUMS.txt`.
2. Open **Setup & Tools** to download Android NDK r27c, .NET SDK 10, and `adb`, then select your own `prod.keys`.
3. Select your legally dumped Switch game in **Port Game**, choose **NXPack (`.nxpack`)**, **Standalone APK** (small games ≤ 1.77 GiB), or **Standard (APK + Data)**, and click **Port Game**.
4. Transfer the `.nxpack` file to your Android phone and open it with **NXUnbound Installer** (no USB debugging or ADB required), or install over USB with **Install on Device**.

See [ADB-Free Install Guide](docs/ADB_FREE_INSTALL.md) and [Install Guide](packaging/INSTALL.md) for packaging limits, scoped-storage handoff details, platform prerequisites (`VC++ Redistributable` on Windows, `glibc 2.34+` on Linux), and CLI options (`--package-format`, `--touch`, `--fps60`, `--romfs-at`). To build or run from source (`Python 3.11+`), see [Development Guide](docs/DEVELOPMENT_GUIDE.md).

## Games

Profile entries below are primarily inherited from upstream `nx2android` (Adreno/Turnip and select Xclipse community reports). Physical NXUnbound Mali verification is tracked separately in [Compatibility Matrix](docs/COMPATIBILITY_MATRIX.md) and [Tested Devices](docs/TESTED_DEVICES.md).

<details>
<summary>Browse 81 game profiles</summary>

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

</details>

See [Port Checklist](docs/PORT_CHECKLIST.md) for the broader porting backlog.

## Documentation

- [Install Guide](packaging/INSTALL.md) · [ADB-Free Install](docs/ADB_FREE_INSTALL.md) · [NXPack Format](docs/NXPACK_FORMAT.md)
- [Release Notes](docs/RELEASE_NOTES.md) · [Changelog](CHANGELOG.md)
- [Architecture Summary](docs/ARCHITECTURE_SUMMARY.md) · [Architecture](docs/ARCHITECTURE.md) · [Research](docs/RESEARCH.md)
- [Compatibility Matrix](docs/COMPATIBILITY_MATRIX.md) · [Tested Devices](docs/TESTED_DEVICES.md) · [Mali Development](docs/MALI_DEVELOPMENT.md)
- [Development Guide](docs/DEVELOPMENT_GUIDE.md) · [Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md)

## Attribution, Legal & License

NXUnbound builds on upstream MIT-licensed work from [shirai91/nx2android](https://github.com/shirai91/nx2android), [seedds/nxnative](https://github.com/seedds/nxnative), and [thehobbit85/nxnative](https://github.com/thehobbit85/nxnative), along with third-party libraries inventoried in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

NXUnbound processes user-supplied Switch dumps locally using user-supplied `prod.keys`. This repository and its releases include no copyrighted game assets, keys, firmware, or generated APKs. Never share keys, firmware, dumps, or APKs in issues or pull requests. NXUnbound is an independent open-source project not affiliated with Nintendo, ARM, Qualcomm, or Google.

NXUnbound and its combined distributions are licensed under GNU General Public License v3.0 only (`GPL-3.0-only`, see [LICENSE](LICENSE)). Inherited upstream files retain their original MIT notices ([nxnative/LICENSE](nxnative/LICENSE)), and every release includes matching source and platform third-party source archives. See [Licensing & Legal Audit](docs/LICENSING_AND_LEGAL_AUDIT.md) and [Upstream Provenance](docs/UPSTREAM_PROVENANCE.md).
