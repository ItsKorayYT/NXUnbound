# ADB-Free Installation Guide & Architecture

NXUnbound v0.6.0 introduces ADB-free installation so you can port your own Switch games on a computer, copy a single file to your Android phone, install, and play without USB debugging, `adb`, root, Shizuku, or manually browsing `Android/data/`.

---

## 1. Choosing a Packaging Format

Both the desktop GUI (**Port Game → Package format**) and CLI (`--package-format nxpack|standalone|standard`) support three output modes:

| Mode | Output | Best For | Device Storage Overhead | Size Limit |
|---|---|---|---|---|
| **NXPack (`.nxpack`)** *(Recommended for ADB-free)* | Single `.nxpack` file + **NXUnbound Installer** APK | Any game, including 4 GB–20+ GB titles | ~1× game data after deleting the `.nxpack` file (temporary space needed while importing) | **No 4 GB limit** (ZIP64) |
| **Standalone APK (`.apk`)** | Single self-contained `.apk` | Small/indie games without needing the companion Installer app | **~2× game data permanently** (installed APK + extracted data in app storage) | **≤ 1.77 GiB (`1.9 GB`)** safe universal preflight ceiling |
| **Standard (APK + Data)** | `<Game>.apk` + `<Game>-data/` | Fast desktop USB/ADB install (`porter install`), shared RomFS (`--romfs-at`), or developer iteration | 1× game data | None |

### Why Standalone APK Has a `1.77 GiB` Preflight Limit

We empirically verified signed streaming APKs with Google `apksigner` and Android 15 (API 35, 64-bit `x86_64` emulator):

- **1.70 GiB signed APK (`1,824,527,345` bytes):** `apksigner verify` passed (`v2 scheme: true`), `adb install` succeeded.
- **2.05 GiB signed APK (`2,202,014,705` bytes):** `apksigner verify` passed (`v2 scheme: true`), `adb install` succeeded on Android 15 64-bit.

However, older Android 10–13 devices and 32-bit `AssetManager` / ZIP32 code paths hit signed 32-bit integer limits at `2 GiB` (`2,147,483,647` bytes), standard ZIP32 EOCD hard-caps APKs at `4 GiB`, and Standalone APKs permanently consume ~2× device storage because Android keeps the base APK installed alongside the extracted files. NXUnbound therefore enforces a safe universal preflight ceiling of **`1,900,000,000` bytes (~1.77 GiB)** and `60,000` files for Standalone APK mode, automatically recommending **NXPack (`.nxpack`)** for larger titles such as *Kirby's Return to Dream Land Deluxe* (~5.4 GiB).

---

## 2. Installing with NXPack + NXUnbound Installer (Recommended)

### One-Time Phone Setup
1. Transfer **`NXUnboundInstaller-v0.6.0.apk`** to your Android phone and tap it to install.
2. When prompted by Android, allow **Install unknown apps** for **NXUnbound Installer**.
3. The Installer is completely offline and local: it requests only `REQUEST_INSTALL_PACKAGES` (no `INTERNET` permission, no `QUERY_ALL_PACKAGES`, no analytics, no root).

### Installing or Updating a Game
1. On desktop, select **NXPack (`.nxpack`)** (or run `porter port <dump> --package-format nxpack`).
2. Copy the resulting `.nxpack` file to your phone (USB MTP, SD card, local LAN transfer, etc.).
3. Tap the `.nxpack` file in your Android file manager or open **NXUnbound Installer → Select `.nxpack` file**.
4. Review the game icon, Title ID, version, integrity summary, and free-storage check, then tap **Install Game**.
5. Confirm Android's standard system package install dialog.
6. The Installer hands off the game data automatically via Android's scoped-storage bridge. Once verified and staged, tap **Launch Game**.
7. You can safely delete the `.nxpack` file from `Downloads` afterward to reclaim space.

---

## 3. Installing with Standalone APK (Small Games Only)

1. On desktop, select **Standalone APK (`.apk`)** (or run `porter port <dump> --package-format standalone`).
2. Copy the single `.apk` file to your phone and tap it to install using Android's standard package installer.
3. Launch the game normally. On first launch (or after installing an updated version), NXUnbound's built-in **Bootstrap screen** extracts and SHA-256-verifies the embedded assets into the game's own external files directory, then immediately starts the game.
4. Every subsequent launch verifies the tiny completion marker (`install_id` + `versionCode`) and jumps directly to native execution with **zero gameplay overhead**.

---

## 4. Scoped-Storage & Security Architecture

Android 11+ restricts cross-app access to `/sdcard/Android/data/<package>/files/` without requiring root or special file-manager hacks. NXUnbound works cleanly within official Android APIs:

```text
[User picks .nxpack via SAF / File Manager]
                │
                ▼
  ┌────────────────────────────────────────────────────────────┐
  │ NXUnbound Installer (org.nxunbound.installer)              │
  │  1. Reads header.json & artwork.png over SAF content://    │
  │  2. Streams app.apk directly into Android PackageInstaller │
  │  3. Registers 1-time 128-bit token for target pkg + signer │
  │  4. Grants FLAG_GRANT_READ_URI_PERMISSION on proxy URI:    │
  │     content://org.nxunbound.installer.nxpack/pack/<token>  │
  └──────────────────────────┬─────────────────────────────────┘
                             │ org.nxunbound.action.IMPORT_NXPACK
                             ▼
  ┌────────────────────────────────────────────────────────────┐
  │ Game App BootstrapActivity (org.nx2a.BootstrapActivity)    │
  │  • Verifies header.package == self AND signer == self      │
  │  • Checks free storage on getExternalFilesDir(null)        │
  │  • Streams & SHA-256-verifies data/ into .nxpack-staging/  │
  │  • Atomically swaps staging into getExternalFilesDir(null) │
  │    while preserving player settings.txt and internal saves │
  │  • Launches NativeActivity (zero runtime overhead after)   │
  └────────────────────────────────────────────────────────────┘
```

### Key Security Properties
- **Proxy `ContentProvider` authentication (`NxPackBridgeProvider`):** Marked `android:exported="false"` with `android:grantUriPermissions="true"`. Every `openFile()` call validates the single-use cryptographic token, checks `getCallingPackage()` matches the expected game package, verifies the caller's live Android signing certificate SHA-256 matches the NXPack's `apk_signer_sha256`, and rejects non-read modes or expired tokens.
- **Zero-trust fallback:** Even without the companion Installer app, launching a game with missing data opens `BootstrapActivity`, which lets the user pick a matching `.nxpack` file directly via Android's System File Picker (SAF).
- **Strict ZIP64 reader (`NxPackZip64Reader`):** Uses Android `ParcelFileDescriptor` (`FileChannel.position`) for bounded-RAM random access on `>4 GiB` archives over `content://` URIs, rejecting path traversal, symlinks, duplicate entries, non-`ZIP_STORED` entries, unmanifested files, and SHA-256 mismatches.

---

## 5. Save Protection, Updates & Recovery

NXUnbound is designed so installing, updating, cancelling, or interrupting an install **never** deletes player saves:

- **Internal save storage is untouched:** Switch saves live in Android internal app storage (`internalDataPath/save/`). Neither the Installer nor `BootstrapActivity` ever touches internal storage or auto-uninstalls the game.
- **Signing identity & package ID preservation:** Games keep their existing deterministic package ID (`org.nx2a.*`) and signing key (`signing-key.json`). Updating a game with a mismatched signing key is cleanly blocked by Android PackageManager (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`) before existing data or saves are touched.
- **User `settings.txt` preserved on update:** Existing player overlay/control preferences in `getExternalFilesDir(null)/settings.txt` are preserved when updating an existing installation.
- **Atomic swap & process-death recovery:** New assets are verified inside `.nxpack-staging/`. During swap, previous owned folders (`mods/`, `RomFS/`, `aoc/`, `sysdata/`, `shaders.dmsv`, `env.txt`, `nx2a-data.json`) are temporarily moved into `.nxpack-backup/`. If the process is killed or fails mid-swap, the next launch automatically restores `.nxpack-backup/` before proceeding.
- **Safe cancellation:** Cancelling an in-progress import cleans up `.nxpack-staging/` and leaves any previously installed game data and saves intact.

---

## 6. Measured Physical Device Verification (Dimensity 9500, Android 16)

Measured on MediaTek Dimensity 9500 (`MT6993`, ARM Mali-G1-Ultra MC12, Android 16 / SDK 36) using an isolated `5.25 GiB` (`5,637,976,728` bytes, `6,109` files) *Kirby's Return to Dream Land Deluxe* `.nxpack` and an isolated `15.2 MiB` ARM64 Standalone APK (`v1 -> v2`):

| Metric | Measured Result |
|---|---|
| On-device `5.25 GiB` NXPack import + SHA-256 verification | **`17.16 s`** (`~313 MB/s` over Android 16 scoped storage) |
| Peak RAM during `5.25 GiB` import | **`84.2 MiB` PSS** (NXUnbound Installer) / **`70.3 MiB` PSS** (Game `BootstrapActivity`) |
| Net device storage delta during & after import | **`+5.31 GiB`** (single extracted copy, zero double-buffering) |
| Warm boot to Frame 1 (through `BootstrapActivity` fast-path) | **`1.67 s`** (`239/239` pipelines prewarmed in `60 ms`, zero overhead vs `v0.5.0-rc2`) |
| Gameplay FPS (1080p docked, `DM_FPS_PIN=60`) | **`59.1–60.1 FPS`** (`p50/p95/p99 16.65 ms`, matches `v0.5.0-rc2`) |
| Repeat launch behavior | **Zero repeated data extraction** (`.nxunbound-install-complete.json` & data untouched) |
| Update & save preservation | **100% preserved** across `v2 -> v3` `.nxpack` update (Kirby save, `settings.txt`, `vk_pipeline_cache.bin`) and `v1 -> v2` Standalone APK update |
