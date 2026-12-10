# NXUnbound v0.6.3

Runtime, compatibility, and usability update bringing *Yoshi's Crafted World* to locked 60 FPS on stock ARM Mali, adding GPU-accelerated BC `copy_b2t` decoding and automatic VRAM/pool reclamation, fixing the *Kirby's Return to Dream Land Deluxe* missing-font launch crash, and automating intermediate build cleanup.

## Changes

- **Playable profile for *Yoshi's Crafted World* (`01006000040C2000`):** Verified at locked 60 FPS with 0 glitches on Dimensity 9500 (ARM Mali-G1-Ultra MC12, stock Vulkan `54.1.0`, Android 16).
- **Vulkan & Mali runtime (`nxnative/dm/android/`):**
  - **FP16 render-target clamp (`DM_VK_FP16_CLAMP`):** Clamps fragment outputs to `R16*_SFLOAT` attachments to finite half-float values, eliminating Mali `NaN`/`Inf` bloom and sky corruption.
  - **GPU compute BC decode for `copy_b2t`:** Decodes block-compressed buffer-to-texture uploads on the GPU on Mali, cutting heavy UE4 stage load stalls from ~6.5 s to ~1.5 s.
  - **VRAM & memory-pool reclamation (`DM_VK_TEX_BUDGET_MB`):** Evicts finalized idle textures, enforces a texture GPU memory budget, and trims idle zero-copy AHB pools and empty image memory blocks (cutting sustained UE4 PSS from ~5.4 GB OOM to ~3.84 GB).
  - **Mali lazy pool cache-clean & `AudioOut` fix:** Flushes CPU caches when backing cached zero-copy pools mid-submission and resolves multi-buffer `AudioOut` release stalls.
- **Shader translator (`nxnative/dm/gfx/shaders/`):** Faster Vulkan shader bundle builds plus `int_inputs` and `BranchElimination` SSA fixes.
- **Automatic system font for *Kirby's Return to Dream Land Deluxe* (`porter/fontcheck.py`, `porter/pipeline.py`, `gui/app.py`):** Automatically picks a shared font with glyph U+25A1 (firmware → configured/CLI font → PC `.ttf`) and blocks builds when no working font is available.
- **Automatic build cleanup (`packaging/prune_workspace.py`, `porter/pipeline.py`, `packaging/build_bundle.py`):** Cleans intermediate build/staging directories automatically after packaging.

## Downloads

- **Windows x64:** `nxunbound-v0.6.3-windows-x64.zip` — extract the full archive (keep `_internal` next to `nxunbound.exe`); includes bundled `NXUnboundInstaller-v0.6.3.apk`; requires the [Microsoft Visual C++ v14 x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/).
- **Linux x64:** `nxunbound-v0.6.3-linux-x64.AppImage` — requires x86_64 Linux with `glibc 2.34+` (`chmod +x` and run, or `--appimage-extract-and-run` without FUSE); includes bundled `NXUnboundInstaller-v0.6.3.apk`.
- **Android Companion Installer:** `NXUnboundInstaller-v0.6.3.apk` — offline APK for installing `.nxpack` files on Android 10+ (API 29+) without ADB or USB debugging.
- Verify all downloads against `SHA256SUMS.txt`. Guides: [ADB-Free Install](https://github.com/ItsKorayYT/NXUnbound/blob/main/docs/ADB_FREE_INSTALL.md) · [Install Guide](https://github.com/ItsKorayYT/NXUnbound/blob/main/packaging/INSTALL.md).

## Licensing & Corresponding Source

Distributed under `GPL-3.0-only` with preserved upstream MIT and third-party notices ([LICENSE](https://github.com/ItsKorayYT/NXUnbound/blob/main/LICENSE), [THIRD_PARTY_NOTICES.md](https://github.com/ItsKorayYT/NXUnbound/blob/main/THIRD_PARTY_NOTICES.md)). Attached compliance assets: `nxunbound-v0.6.3-source.tar.gz`, platform `*-deps.txt`, `nxunbound_compat.json`, `RELEASE_COMMIT.txt`, and `SHA256SUMS.txt`. Matching pinned CPython 3.12.14 / Qt 6.12.0 third-party source archives (`nxunbound-third-party-sources-20260825-windows-x64.zip`, `nxunbound-third-party-sources-20260825-linux-x64.zip`) are permanently hosted at [`third-party-sources-20260825`](https://github.com/ItsKorayYT/NXUnbound/releases/tag/third-party-sources-20260825).
