# NXUnbound Release Checklist

Use this checklist before tagging or publishing any public release of **NXUnbound**.

---

## 1. Git & Checkpoint Integrity
- [ ] All historical rollback checkpoints remain untouched:
  - `mali-phase1-checkpoint` (`f2b1820b`)
  - `mali-phase2-checkpoint` (`4c9b77bf`)
  - `mali-phase3-checkpoint` (`1efd8834`)
  - `mali-phase4-checkpoint` (`cdcfddb3`)
- [ ] Working tree on release branch is clean (`git status` reports zero untracked or dirty files).
- [ ] Version in `porter/__init__.py` matches the target release tag (e.g., `0.5.0` for `v0.5.0`).
- [ ] `CHANGELOG.md` has a dated section for the target version.

## 2. Automated Tests & Native Builds
- [ ] Full host unit suite passes: `python -m unittest discover tests`
- [ ] Architecture layer checks pass: `python tests/arch_rules.py`
- [ ] README & game profile tables match: `python docs/gen_tables.py --check`
- [ ] Licensing & packaging compliance tests pass: `python -m unittest tests/test_licensing_packaging.py`
- [ ] Android native host compiles cleanly with NDK r27c (both debug and `--release`) with zero errors.
- [ ] Desktop GUI launches cleanly and renders NXUnbound branding, icons, and all four screens.

## 3. Privacy, Hygiene & Legal Compliance
- [ ] Zero game dumps (`.nsp`, `.xci`, `.nsz`, `.xcz`, `.nca`), `prod.keys`, `title.keys`, signing keys, firmware, or APKs in tracked files or commit history.
- [ ] Zero personal home paths (`C:\Users\...`, `/Users/...`, `/home/...`), LAN IP addresses, device serials, or private logs in tracked files or commit history.
- [ ] `LICENSE` is exact FSF `GPL-3.0-only` (SHA-256 `8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903`).
- [ ] `nxnative/LICENSE` (upstream MIT) and all `nxnative/dm/third_party/*/LICENSE*` files are intact.
- [ ] `THIRD_PARTY_NOTICES.md` and `docs/LICENSING_AND_LEGAL_AUDIT.md` are up to date, and maintainer has reviewed Section 5 (unresolved legal/hosting risks).

## 4. Packaging & GPLv3 Corresponding Source
- [ ] `python packaging/build_bundle.py --source-only` produces `dist/nxunbound-<version>-source.tar.gz` cleanly. Use `--from-worktree` for an unpublished tracked-file snapshot and record its Git tree hash.
- [ ] Binary bundles include `LICENSE`, `UPSTREAM_MIT_LICENSE`, `THIRD_PARTY_NOTICES.md`, `CORRESPONDING_SOURCE.txt`, `BUILD_PYTHON_DEPS.txt`, and `nxnative/LICENSE`.
- [ ] On Windows: custom PyInstaller bootloader rebuilt locally via `python packaging/build_bootloader.py`.
- [ ] On Linux: AppImage smoke test passes (`--appimage-extract-and-run` and FUSE mount).
- [ ] GitHub Release assets include all platform archives, `*-deps.txt` manifests, `nxunbound-<version>-source.tar.gz`, and SHA-256 checksums.

## 5. Publication Authorization
- [ ] Maintainer explicitly approves repository creation / remote push / release tag publication.
- [ ] Independent off-GitHub backup mirror updated prior to public announcement.
