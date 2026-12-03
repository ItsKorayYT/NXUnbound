# NXPack (`.nxpack`) Archive Specification — Format v1

`NXPack` is NXUnbound's versioned, single-file, streamable game package format for ADB-free Android installation. It bundles a signed game APK and its complete generated external data pack into one large-file-safe archive that installs without USB debugging, root, Shizuku, or manual `Android/data/` file management.

---

## 1. Container & Design Goals

- **Container:** Standard ZIP with **ZIP64 extensions** (`allowZip64=True`, supporting archives well beyond 4 GiB; hard sanity cap 128 GiB / 250,000 data files).
- **Compression:** **`ZIP_STORED` (method `0`) everywhere**.
  - Avoids wasting CPU and wall-clock time recompressing multi-gigabyte RomFS/shader assets that are already compressed or binary-packed.
  - Enables constant-memory **1 MiB buffered streaming** on both desktop (creation/verification) and Android (direct streaming to `PackageInstaller` and app-private external storage).
  - Eliminates ZIP decompression-bomb attacks (compressed size must equal uncompressed size for every entry).
- **Atomic writes:** Desktop packaging writes to `<output>.nxpack.partial` and atomically replaces `<output>.nxpack` only after the archive and trailing `manifest.json` are finalized.

---

## 2. Archive Entry Layout

Entries are written in deterministic order so the Android Installer can render game metadata and artwork in O(1) time without scanning gigabytes of data:

| Index | Entry Path | Required | Purpose |
|---:|---|---|---|
| `0` | `header.json` | Yes | Instant preview metadata (`<= 64 KiB`), read first over Android SAF `content://` URIs. |
| `1` | `artwork.png` | No | Optional PNG game icon (`<= 8 MiB`) displayed by the NXUnbound Installer. |
| `2` | `app.apk` | Yes | Signed game APK (`<= 256 MiB`) streamed directly to Android `PackageInstaller`. |
| `3..N-1` | `data/<rel>` | Yes | Complete generated data pack (`mods/`, `RomFS/`, `aoc/`, `sysdata/`, `shaders.dmsv`, `env.txt`, `settings.txt`, `nx2a-data.json`, optional fonts / `fpslock.tsv`). |
| `N` | `manifest.json` | Yes | Complete per-file SHA-256 and byte-size integrity manifest (`<= 64 MiB`), written last in a single pass and bound to `header.json` via `header_sha256`. |

### Allowed `data/` Entries

Top-level files inside `data/` are strictly allowlisted:

- `nx2a-data.json`, `env.txt`, `settings.txt`, `shaders.dmsv`, `fpslock.tsv`, `nintendo_ext.ttf`, `standard.ttf`

Top-level directories inside `data/` are strictly allowlisted:

- `mods/`, `RomFS/`, `aoc/`, `sysdata/`

### Forbidden Content (Rejected at Build and Import Time)

NXPack builders and Android/desktop verifiers reject any entry matching:

- Switch dumps or key files: `.nsp`, `.nsz`, `.xci`, `.xcz`, `.nca`, `.keys`, `.keystore`, `.jks`, `.p12`, `.pem`, `prod.keys`, `title.keys`, `signing-key.json`, `*-signing-key.json`
- Personal save directories: `save/`, `saves/`
- `DM_SAVE=` overrides inside `env.txt`
- Path traversal (`..`, `.`, leading/trailing `/`, `\`, NUL, control characters, paths `> 512` UTF-8 bytes)
- POSIX symlinks (`S_IFLNK = 0o120000` in ZIP external attributes)
- Duplicate ZIP entry names or unexpected top-level entries
- Non-`ZIP_STORED` compression methods (`compress_type != 0`) or mismatched compressed/uncompressed sizes

---

## 3. JSON Schemas

### `header.json`

```json
{
  "format": "nxunbound-nxpack",
  "format_version": 1,
  "min_runtime_version": "0.6.0",
  "builder_version": "0.6.0",
  "created_at": "2026-12-03T21:00:00Z",
  "install_id": "<32-hex-char deterministic build hash>",
  "package": "org.nx2a.example",
  "title_id": "01006b601380e000",
  "name": "Example Game",
  "game_version": "1.0.0",
  "display_version": "1.0.0",
  "version_code": 1,
  "signer_sha256": "<64-hex-char APK v2 signing cert SHA-256>",
  "apk_size": 12345678,
  "apk_sha256": "<64-hex-char SHA-256 of app.apk>",
  "has_artwork": true,
  "artwork_size": 45678,
  "artwork_sha256": "<64-hex-char SHA-256 of artwork.png>",
  "total_files": 6105,
  "total_bytes": 5600000000,
  "dlc": [],
  "sysdata": [],
  "requires": [],
  "preset": "recommended",
  "compressed_romfs": false
}
```

### `manifest.json`

Written as the final entry after streaming `app.apk` and all `data/...` files in a single pass:

```json
{
  "format": "nxunbound-nxpack",
  "format_version": 1,
  "install_id": "<matches header.json>",
  "package": "org.nx2a.example",
  "title_id": "01006b601380e000",
  "version_code": 1,
  "signer_sha256": "<matches header.json>",
  "header_sha256": "<64-hex-char SHA-256 of raw header.json bytes>",
  "apk_size": 12345678,
  "apk_sha256": "<matches header.json>",
  "total_files": 6105,
  "total_bytes": 5600000000,
  "files": [
    {
      "path": "env.txt",
      "size": 182,
      "sha256": "<64-hex-char SHA-256>"
    }
  ]
}
```

---

## 4. Verification Rules

Both the desktop CLI (`python -m porter nxpack verify <file.nxpack>`) and the Android game runtime (`org.nx2a.DataInstaller` / `org.nx2a.NxPackZip64Reader`) enforce:

1. Valid ZIP / ZIP64 structure with no duplicate names, no symlinks, and `ZIP_STORED` on every entry.
2. `header.json` and `manifest.json` exist within size bounds, declare `format == "nxunbound-nxpack"` and `format_version == 1`, and agree on `package`, `title_id`, `version_code`, `install_id`, `signer_sha256`, `apk_size`, `apk_sha256`, `total_files`, and `total_bytes`.
3. `manifest.json.header_sha256` matches the exact SHA-256 of `header.json`.
4. `app.apk` size and SHA-256 match `header.json` and `manifest.json`, and its APK Signature Scheme v2 certificate SHA-256 matches `signer_sha256`.
5. On Android import, `header.package` must match the running game's `getPackageName()` and `header.signer_sha256` must match the running game's actual installed signing certificate SHA-256.
6. Every file in `manifest.json.files` is streamed through SHA-256 as it is written, and `mods/` must include a rewritten module (`mods/*.patched.bin`); any size mismatch, hash mismatch, missing entry, or extra unmanifested `data/` entry aborts the install and rolls back atomically.

---

## 5. CLI Tools

```bash
# Port a game directly into an NXPack archive
python -m porter port "<game.xcz>" --package-format nxpack

# Fast O(1) metadata inspection
python -m porter nxpack inspect "<Game>.nxpack" --json

# Full streaming integrity verification
python -m porter nxpack verify "<Game>.nxpack"

# Wrap an existing standard APK + data folder into an NXPack
python -m porter nxpack create "<Game>.apk" "<Game>-data" -o "<Game>.nxpack"
```
