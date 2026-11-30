# Upstream synchronization

NXUnbound follows [shirai91/nx2android](https://github.com/shirai91/nx2android). The public snapshot records its last reviewed [upstream baseline](../data/upstream-baseline.txt). The archived private checkpoints are documented in [Upstream provenance](UPSTREAM_PROVENANCE.md).

On `ItsKorayYT/NXUnbound`, enable GitHub Actions and put the upstream sync workflow on the default branch to enable scheduled and manual reports. The analyzer uses the canonical upstream URL directly. The optional draft-PR controls below are configured in the official repository's Actions settings.

## Scheduled and manual reports

The read-only check runs at 06:00 UTC and supports manual dispatch. It fetches upstream into a local tracking ref, compares the reviewed baseline with the upstream tip, and reports new commits, profile changes, dependency changes, and conflicts. The analyzer uses Git objects and does not change the worktree. It stops if upstream rewrites the tracking ref or the tip does not descend from the reviewed baseline.

```bash
python devtools/upstream_sync.py --fetch --report-md sync_report.md --report-json sync_report.json
```

The analyzer accepts a local `--upstream-ref` for offline review. A fresh clone needs the upstream Git objects for its first analysis. Use Git with `git merge-tree --merge-base` support.

For eligible profile-only changes, CI applies the reviewed three-way result as an ordinary public commit, updates the baseline, regenerates the game tables, and runs the tests and Android build. The candidate has one parent in the public history. Runtime changes, game-specific Python patches, assets, dependencies, and licensing changes require manual review. A failed test makes the candidate unavailable for a draft PR.

A draft PR requires manual workflow dispatch with **Publish a draft PR** enabled, `NXUNBOUND_SYNC_DRAFTS=true`, an approved `upstream-draft-review` environment, and the necessary GitHub permissions. The draft step checks the current public base, candidate parent, and recorded upstream tip. Scheduled runs never create a branch or a PR.

## Manual integration

Review `git diff <reviewed-baseline> <upstream-tip>` in an isolated worktree. Import individual reviewed changes and record the upstream commit in the integration message. Regenerate the game tables and update `data/upstream-baseline.txt` only when every change through that commit has been reviewed. Keep original license and copyright notices. Preserve the Phase 1–4 code and test hardware overlaps on the relevant GPU before integrating them.

```bash
python -m unittest discover tests
python tests/arch_rules.py
python docs/gen_tables.py --check
python nxnative/dm/android/build.py --game 01006B601380E000 --ndk "$NDK" --out build/sync-check --lib --release --jobs 4
```
