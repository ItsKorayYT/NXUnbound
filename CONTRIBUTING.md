# Contributing to NXUnbound

Thank you for helping build **NXUnbound**. Read [docs/DEVELOPMENT_GUIDE.md](docs/DEVELOPMENT_GUIDE.md) for local setup, test commands, and Conventional Commits formatting, and [docs/ARCHITECTURE_SUMMARY.md](docs/ARCHITECTURE_SUMMARY.md) for how the layers fit together.

## Legal & Clean-Room Boundaries (Strictly Enforced)

Never commit, paste, or upload any of the following in pull requests, issues, or discussions:
- Game dumps (`NSP`, `XCI`, `NSZ`, `XCZ`), extracted `RomFS`, `NSO`/`NRO` binaries, or generated game APKs
- `prod.keys`, `title.keys`, console firmware `.nca` files, or signing keys (`*-signing-key.json`, `.keystore`)
- Proprietary Nintendo or NVIDIA SDK headers, libraries, or confidential documentation
- Personal file paths, local LAN IP addresses, or private device serials

## Licensing of Contributions

NXUnbound distributes original contributions and the combined work under **GPL-3.0-only** ([LICENSE](LICENSE)). By opening a pull request, you agree to license your original contributions under `GPL-3.0-only` (include `SPDX-License-Identifier: GPL-3.0-only` on new source files).

When adapting upstream MIT code from [shirai91/nx2android](https://github.com/shirai91/nx2android) or [seedds/nxnative](https://github.com/seedds/nxnative), preserve original license notices and include:
`Adapted from <upstream repo> <commit> under the MIT License` in the commit body and PR description.

## Real-Device Verification Rule

Every pull request touching the Android runtime, Vulkan backend, shader translator, overlay, or game profiles requires **at least one run on a real Android device** performed by its author before submission.

Your PR description should state:
- Device, SoC, and GPU (e.g., Dimensity 9500 / ARM Mali-G1-Ultra MC12, Snapdragon / Adreno, Exynos / Xclipse)
- Vulkan driver and version (stock vendor driver or Mesa Turnip)
- Game name, Title ID, and update version
- NXUnbound commit used
- Baseline behavior vs behavior with your change (and playtest duration / sanitized metrics or log excerpts)

Community testers confirm and broaden verified results across additional hardware; they do not replace the author's initial hardware verification.

## Architecture & Host Tests

Every PR must pass:
```bash
python -m unittest discover tests
python tests/arch_rules.py
python docs/gen_tables.py --check
```

Key layer boundaries enforced by `tests/arch_rules.py`:
- **No game-specific branches in core code** (`nxnative/dm/android/`, `nxnative/dm/host/`, `nxnative/dm/gfx/`): per-game settings belong in `nxnative/dm/games/<title ID>/android.tsv` or `patches.py`.
- **No pipeline logic in `gui/`**: the desktop UI drives `python -m porter` via `gui/runner.py`.
- **Zero gameplay overhead in UI/profiling**: diagnostic instrumentation (`DM_VK_RECORDER`, `DM_LOAD_PROF`, `DM_VK_TIMELINE`) must stay strictly opt-in and zero-cost when disabled.

## Game Profiles

An `android.tsv` profile certifies that a title has been brought up on real Android hardware. A profile PR includes your own device run, a `tested` row, the game page `nxnative/dm/games/<title ID>/README.md` (following [docs/GAME_README_TEMPLATE.md](docs/GAME_README_TEMPLATE.md)), and updated tables via `python docs/gen_tables.py`. For unported experiments, use `porter port --experimental` locally rather than opening a profile PR.

## Scope & Commit Discipline

- Keep pull requests focused on one logical change.
- Follow Conventional Commits (`feat(vk): ...`, `fix(gui): ...`, `perf(mali): ...`, `docs: ...`) verified by `.githooks/commit_msg.py`.
- Report only measurements you actually recorded—never extrapolate untested claims.
