#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# NXUnbound upstream synchronization analyzer & safe integration helper.
# Tracks https://github.com/shirai91/nx2android without ever auto-merging into production
# or auto-resolving complex Vulkan/Mali conflicts.
import argparse, json, re, subprocess, sys
from pathlib import Path

UPSTREAM_URL = 'https://github.com/shirai91/nx2android.git'
UPSTREAM_BRANCH = 'main'
TRACKING_REF = 'refs/remotes/upstream/main'
UPSTREAM_BASELINE = (Path(__file__).resolve().parents[1] / 'data/upstream-baseline.txt').read_text(encoding='ascii').strip()

PROTECTED_PATHS = (
    'LICENSE',
    'THIRD_PARTY_NOTICES.md',
    'docs/LICENSING_AND_LEGAL_AUDIT.md',
    'docs/BRAND_GUIDE.md',
    'docs/brand/',
    'docs/screenshots/',
    'gui/theme.py',
    '.github/',
    'packaging/',
    'data/nxunbound_compat.json',
    'nxnative/dm/android/pixel_font_latin1.h',
    'nxnative/dm/tools/make_builtin_latin1_font.py',
)

COMPLEX_VULKAN_PREFIXES = (
    'nxnative/dm/android/gfx_vk',
    'nxnative/dm/android/perf_android.c',
    'nxnative/dm/android/vk_early_kick.h',
    'nxnative/dm/android/vk_perf_recorder',
    'nxnative/dm/android/shaders/',
    'nxnative/dm/host/nvn_dirty',
)


def _git(repo, *args, check=True):
    r = subprocess.run(['git', '-C', str(repo), *args], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if check and r.returncode != 0:
        raise RuntimeError(f'git {" ".join(args)} failed: {r.stderr.strip() or r.stdout.strip()}')
    return r


def is_complex_vulkan(path):
    return any(path.startswith(p) for p in COMPLEX_VULKAN_PREFIXES)


def is_protected(path):
    return any(path == p or (p.endswith('/') and path.startswith(p)) for p in PROTECTED_PATHS)


def dry_run_conflicts(repo, base_ref, upstream_ref, baseline):
    """Non-destructive conflict detection using `git merge-tree --write-tree --name-only`."""
    r = _git(repo, 'merge-tree', '--write-tree', f'--merge-base={baseline}', '--name-only', '--no-messages', '-z',
             base_ref, upstream_ref, check=False)
    tree, _, paths = r.stdout.partition('\0')
    tree = tree.strip()
    if r.returncode == 0 and re.fullmatch(r'[0-9a-f]{40,64}', tree):
        return [], tree
    if r.returncode != 1 or not re.fullmatch(r'[0-9a-f]{40,64}', tree):
        raise RuntimeError(f'git merge-tree could not check the candidate: {r.stderr.strip()}')
    return sorted(set(paths.split('\0')) - {''}), None


def analyze(repo, base_ref, upstream_ref, upstream_url=UPSTREAM_URL, *, baseline=UPSTREAM_BASELINE):
    repo = Path(repo).resolve()
    base_sha = _git(repo, 'rev-parse', '--verify', '--end-of-options', f'{base_ref}^{{commit}}').stdout.strip()
    up_sha = _git(repo, 'rev-parse', '--verify', '--end-of-options', f'{upstream_ref}^{{commit}}').stdout.strip()
    common = _git(repo, 'merge-base', base_sha, up_sha, check=False)
    if common.returncode not in (0, 1):
        raise RuntimeError(common.stderr.strip() or 'Could not compute upstream ancestry.')
    mb = common.stdout.strip()
    if not mb:
        mb = _git(repo, 'rev-parse', '--verify', '--end-of-options', f'{baseline}^{{commit}}').stdout.strip()
        if _git(repo, 'merge-base', '--is-ancestor', mb, up_sha, check=False).returncode:
            raise RuntimeError('The upstream tip does not descend from the reviewed upstream baseline.')

    # The separately published snapshot does not have upstream commits as parents.
    log_out = _git(repo, 'log', '--format=%H%x09%h%x09%ad%x09%s', '--date=short', f'{mb}..{up_sha}').stdout
    commits = []
    for ln in log_out.splitlines():
        if not ln.strip():
            continue
        full, short, date, subj = (ln.split('\t', 3) + ['', '', '', ''])[:4]
        commits.append({'sha': full, 'short': short, 'date': date, 'subject': subj})

    # Changed files in merge_base..up_sha
    changed = _git(repo, 'diff', '--name-status', '--no-renames', '-z', f'{mb}..{up_sha}').stdout.rstrip('\0').split('\0')
    new_profiles, updated_profiles, runtime_changes, dep_license_changes, protected_touches = set(), set(), [], [], []
    review_touches = []
    for status, path in zip(changed[::2], changed[1::2]):
        m_prof = re.match(r'^nxnative/dm/games/(0100[0-9A-F]{12})/(.+)$', path)
        if m_prof:
            tid, sub = m_prof.group(1), m_prof.group(2)
            if sub in ('android.tsv', 'game.tsv') and status == 'A':
                new_profiles.add(tid)
            else:
                updated_profiles.add(tid)
        if path == 'nxnative/dm/settings.tsv' or path.startswith(('nxnative/dm/android/', 'nxnative/dm/host/', 'nxnative/dm/gfx/')):
            runtime_changes.append(f'{status} {path}')
        if (
            path in ('requirements.txt', 'LICENSE', 'nxnative/LICENSE', 'THIRD_PARTY_NOTICES.md')
            or path.startswith('nxnative/dm/third_party/')
            or re.search(r'(?:^|/)(?:license|licence|copying|ofl|patents|notice)(?:[._-]|$)', path, re.I)
            or path.endswith(('.lock', '.csproj', 'pyproject.toml'))
        ):
            dep_license_changes.append(f'{status} {path}')
        if is_protected(path):
            protected_touches.append(f'{status} {path}')
        # Draft automation only handles profile data and its documentation. Game
        # profile Python patches and all executable/build inputs require review.
        if not re.fullmatch(r'nxnative/dm/games/0100[0-9A-F]{12}/(?:[A-Za-z0-9_-]+\.tsv|README\.md)', path):
            review_touches.append(f'{status} {path}')

    updated_profiles -= new_profiles
    new_features = [c for c in commits if re.match(r'^feat(?:\([^)]+\))?!?:', c['subject'])]
    conflicts, merge_tree = dry_run_conflicts(repo, base_sha, up_sha, mb)
    clean_merge = merge_tree is not None
    vulkan_conflicts = [c for c in conflicts if is_complex_vulkan(c)]
    protected_conflicts = [c for c in conflicts if is_protected(c)]

    auto_pr_safe = bool(commits) and clean_merge and not any((protected_touches, review_touches, dep_license_changes))

    return {
        'upstream_url': upstream_url,
        'base_ref': base_ref,
        'base_sha': base_sha,
        'upstream_ref': upstream_ref,
        'upstream_sha': up_sha,
        'merge_base': mb,
        'merge_tree': merge_tree,
        'new_commit_count': len(commits),
        'commits': commits,
        'new_game_profiles': sorted(new_profiles),
        'updated_game_profiles': sorted(updated_profiles),
        'new_features': new_features,
        'runtime_changes': runtime_changes,
        'dependency_or_license_changes': dep_license_changes,
        'protected_touches': protected_touches,
        'manual_review_touches': review_touches,
        'clean_merge': clean_merge,
        'conflicts': conflicts,
        'vulkan_conflicts': vulkan_conflicts,
        'protected_conflicts': protected_conflicts,
        'auto_pr_safe': auto_pr_safe,
    }


def render_markdown(rep):
    lines = [
        '# NXUnbound Upstream Synchronization Report',
        '',
        f'- **Upstream:** `{rep["upstream_url"]}` (`{rep["upstream_ref"]}` @ `{rep["upstream_sha"]}`)',
        f'- **NXUnbound Base:** `{rep["base_ref"]}` @ `{rep["base_sha"]}` (merge base `{rep["merge_base"]}`)',
        f'- **New Upstream Commits:** **{rep["new_commit_count"]}**',
        f'- **Dry-run merge:** {"Clean" if rep["clean_merge"] else "Conflicts require manual integration"}',
        f'- **Profile-only draft candidate:** {"Eligible" if rep["auto_pr_safe"] else "Unavailable"}',
        '',
    ]
    if not rep['new_commit_count']:
        lines.append('NXUnbound is currently up to date with the tracked upstream ref.')
        return '\n'.join(lines) + '\n'

    lines += [
        '## Summary',
        '',
        f'- **New game profiles:** {len(rep["new_game_profiles"])}',
        f'- **Updated game profiles:** {len(rep["updated_game_profiles"])}',
        f'- **New features (`feat`):** {len(rep["new_features"])}',
        f'- **Runtime / Vulkan file changes:** {len(rep["runtime_changes"])}',
        f'- **Dependency / Licensing file changes:** {len(rep["dependency_or_license_changes"])}',
        f'- **Potential merge conflicts:** {len(rep["conflicts"])} (Complex Vulkan conflicts: {len(rep["vulkan_conflicts"])}, Protected NXUnbound conflicts: {len(rep["protected_conflicts"])})',
        '',
    ]
    lines += ['### New upstream commits'] + [f'- `{c["short"]}` {c["subject"]}' for c in rep['commits'][:30]] + ['']
    if rep['new_game_profiles']:
        lines += ['### New Game Profiles'] + [f'- `{tid}`' for tid in rep['new_game_profiles']] + ['']
    if rep['updated_game_profiles']:
        lines += ['### Updated Game Profiles'] + [f'- `{tid}`' for tid in rep['updated_game_profiles'][:30]] + ['']
    if rep['new_features']:
        lines += ['### New Features'] + [f'- `{c["short"]}` ({c["date"]}) {c["subject"]}' for c in rep['new_features'][:30]] + ['']
    if rep['runtime_changes']:
        lines += ['### Runtime & Vulkan Changes'] + [f'- `{x}`' for x in rep['runtime_changes'][:40]] + ['']
    if rep['dependency_or_license_changes']:
        lines += ['### Dependency & Licensing Changes (Requires Compliance Review)'] + [f'- `{x}`' for x in rep['dependency_or_license_changes']] + ['']
    if rep['protected_touches']:
        lines += ['### NXUnbound files requiring review'] + [f'- `{x}`' for x in rep['protected_touches']] + ['']
    if rep['conflicts']:
        lines += ['### Potential Merge Conflicts (Never Auto-Resolved)'] + [f'- `{c}`' for c in rep['conflicts']] + ['']
    lines += [
        '### Guardrails',
        '- Never auto-merge into production `main`.',
        '- Preserve `LICENSE` (`GPL-3.0-only`), upstream MIT notices, NXUnbound branding, Phase 1–4 Mali optimizations, and all rollback checkpoint tags.',
        '- Run `python -m unittest discover tests`, `python tests/arch_rules.py`, `python docs/gen_tables.py --check`, and NDK r27c host build before approving.',
    ]
    return '\n'.join(lines) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='Analyze upstream shirai91/nx2android changes for NXUnbound.')
    ap.add_argument('--repo', default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument('--upstream-url', default=UPSTREAM_URL)
    ap.add_argument('--upstream-branch', default=UPSTREAM_BRANCH)
    ap.add_argument('--upstream-ref', default='', help='Local ref to compare against')
    ap.add_argument('--base', default='HEAD', help='NXUnbound base ref')
    ap.add_argument('--baseline', default=UPSTREAM_BASELINE, help='Reviewed upstream commit for a separate public history')
    ap.add_argument('--fetch', action='store_true', help='Fetch upstream URL into refs/remotes/upstream/<branch> first')
    ap.add_argument('--report-md', default='', help='Write Markdown report to this path')
    ap.add_argument('--report-json', default='', help='Write JSON report to this path')
    ap.add_argument('--json', action='store_true', help='Print JSON to stdout instead of Markdown')
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    up_ref = args.upstream_ref or TRACKING_REF
    if args.fetch:
        target = f'refs/remotes/upstream/{args.upstream_branch}'
        _git(repo, 'fetch', '--no-tags', '--', args.upstream_url, f'refs/heads/{args.upstream_branch}')
        latest = _git(repo, 'rev-parse', '--verify', 'FETCH_HEAD').stdout.strip()
        old = _git(repo, 'rev-parse', '--verify', target, check=False)
        previous = old.stdout.strip()
        if old.returncode == 0 and _git(repo, 'merge-base', '--is-ancestor', previous, latest, check=False).returncode:
            raise RuntimeError(f'Upstream rewrote {target}. Review the divergence before updating the tracking ref.')
        _git(repo, 'update-ref', target, latest, previous)
        up_ref = target
    elif not args.upstream_ref and _git(repo, 'rev-parse', '--verify', up_ref, check=False).returncode:
        up_ref = args.baseline

    rep = analyze(repo, args.base, up_ref, args.upstream_url, baseline=args.baseline)
    md = render_markdown(rep)
    if args.report_md:
        Path(args.report_md).write_text(md, encoding='utf-8')
    if args.report_json:
        Path(args.report_json).write_text(json.dumps(rep, indent=2), encoding='utf-8')
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    print(json.dumps(rep, indent=2) if args.json else md)
    return 0


if __name__ == '__main__':
    sys.exit(main())
