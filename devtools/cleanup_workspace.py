#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Audit and prune disposable build caches, staged releases, intermediate game
port build folders (*_build/), and large scratch logs without touching game
ROMs (.xcz/.nsp/.xci/.nsz), keys, saves, or active source trees.

Usage:
    python devtools/cleanup_workspace.py            # dry-run report (safe)
    python devtools/cleanup_workspace.py --apply    # delete listed items
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
from pathlib import Path

PROTECTED_EXTS = {'.xcz', '.nsp', '.xci', '.nsz', '.keys', '.keystore', '.jks'}
RELEASE_DIR_RE = re.compile(r'^NXUnbound-(v\d+\.\d+.*|third-party-sources-.*)$')
GAME_BUILD_DIR_RE = re.compile(r'^[0-9A-Fa-f]{16}_build$')
LOG_FILE_NAMES = {'android-log.txt', 'driver-log.txt', 'log.txt'}


def _handle_readonly(func, path, exc_info):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    total = 0
    stack = [str(path)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        else:
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def contains_protected(path: Path) -> bool:
    if path.is_file():
        return path.suffix.lower() in PROTECTED_EXTS
    for root, dirs, files in os.walk(path):
        if Path(root).name.lower() == 'saves':
            return True
        for f in files:
            if Path(f).suffix.lower() in PROTECTED_EXTS:
                return True
    return False


def find_targets(repo_root: Path, workspace_root: Path) -> list[tuple[Path, str]]:
    targets: list[tuple[Path, str]] = []

    # 1. Repo build / dist / pytest caches
    for sub in ('build', 'dist', '.pytest_cache'):
        p = repo_root / sub
        if p.exists():
            targets.append((p, 'repo build/dist cache'))

    # 2. Published release staging folders & archives in workspace root
    if workspace_root.is_dir() and workspace_root != repo_root:
        for entry in workspace_root.iterdir():
            if RELEASE_DIR_RE.match(entry.name):
                targets.append((entry, 'release staging artifact'))
            elif entry.is_file() and entry.name in LOG_FILE_NAMES:
                targets.append((entry, 'workspace scratch log'))
            elif entry.is_dir() and entry.name in ('.rc-venv', '.rc-linux-venv', '.public-win-venv', '.win-icon-test'):
                targets.append((entry, 'stale test/rc virtualenv'))

    # 3. Intermediate <titleID>_build/ folders anywhere under workspace
    scan_root = workspace_root if workspace_root.is_dir() else repo_root
    for root, dirs, _files in os.walk(scan_root):
        # Skip heavy / active toolchains and git internals
        dirs[:] = [d for d in dirs if d not in ('.git', '.android-sdk', '.clean-win-py31214', 'node_modules')]
        for d in list(dirs):
            if GAME_BUILD_DIR_RE.match(d):
                p = Path(root) / d
                targets.append((p, 'intermediate game _build folder'))
                dirs.remove(d)

    # Deduplicate and filter out anything containing protected user files
    seen: set[Path] = set()
    safe: list[tuple[Path, str]] = []
    for p, reason in targets:
        rp = p.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        if contains_protected(p):
            continue
        safe.append((p, reason))
    return safe


def fmt_size(num_bytes: int) -> str:
    if num_bytes >= 1 << 30:
        return f'{num_bytes / (1 << 30):.2f} GB'
    return f'{num_bytes / (1 << 20):.1f} MB'


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--apply', action='store_true', help='Actually delete the listed items (default is dry-run)')
    ap.add_argument('--workspace', type=Path, default=None, help='Parent workspace root (default: repo parent)')
    args = ap.parse_args(argv)

    repo_root = Path(__file__).resolve().parent.parent
    workspace_root = args.workspace.resolve() if args.workspace else repo_root.parent

    targets = find_targets(repo_root, workspace_root)
    if not targets:
        print('Workspace is clean — no disposable build caches, staging dirs, or *_build folders found.')
        return 0

    total = 0
    rows = []
    for p, reason in targets:
        sz = dir_size(p)
        total += sz
        rows.append((sz, p, reason))
    rows.sort(reverse=True)

    mode = 'DELETING' if args.apply else 'DRY-RUN (pass --apply to delete)'
    print(f'=== {mode} ===')
    for sz, p, reason in rows:
        print(f'  {fmt_size(sz):>10s}  {reason:32s}  {p}')
        if args.apply:
            if p.is_dir() and not p.is_symlink():
                shutil.rmtree(p, onexc=_handle_readonly)
            else:
                try:
                    os.chmod(p, stat.S_IWRITE)
                except OSError:
                    pass
                p.unlink(missing_ok=True)
    print(f'Total {"reclaimed" if args.apply else "reclaimable"}: {fmt_size(total)}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
