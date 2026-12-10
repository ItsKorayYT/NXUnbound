#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Fast, resumable GitHub Release uploader for staged NXUnbound release directories.

Creates a draft release (or resumes an existing draft for the same tag), uploads each file
individually with automatic retry on transient network/408 timeouts, verifies exact byte
sizes on GitHub, and publishes the release only once every asset is confirmed intact.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path


def gh_json(*args):
    out = subprocess.check_output(['gh', 'api', *args], text=True)
    return json.loads(out)


def compute_sha256sums(stage_dir: Path):
    files = sorted(p.name for p in stage_dir.iterdir() if p.is_file() and p.name != 'SHA256SUMS.txt')
    lines = []
    for name in files:
        h = hashlib.sha256()
        with (stage_dir / name).open('rb') as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b''):
                h.update(chunk)
        lines.append(f'{h.hexdigest()}  {name}')
    (stage_dir / 'SHA256SUMS.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return lines


def find_release(repo: str, tag: str, title: str = ''):
    rels = gh_json(f'repos/{repo}/releases?per_page=30')
    for r in rels:
        if r.get('tag_name') == tag:
            return r
    if title:
        for r in rels:
            if r.get('draft') and r.get('name') == title:
                return r
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('tag', help='Git tag to publish (must already be pushed, e.g. v0.6.2)')
    ap.add_argument('stage_dir', type=Path, help='Directory containing all staged release files')
    ap.add_argument('--repo', default='ItsKorayYT/NXUnbound')
    ap.add_argument('--title', default='')
    ap.add_argument('--notes-file', type=Path, required=True)
    ap.add_argument('--latest', action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument('--draft', action='store_true', help='Leave release as draft after uploading all assets')
    ap.add_argument('--clean-stage', action=argparse.BooleanOptionalAction, default=True,
                    help='Remove stage_dir after verified non-draft publish to prevent release folder buildup (use --no-clean-stage to keep)')
    ap.add_argument('--retries', type=int, default=5)
    args = ap.parse_args(argv)

    stage = args.stage_dir.resolve()
    if not stage.is_dir():
        sys.exit(f'Stage directory not found: {stage}')
    if not args.notes_file.is_file():
        sys.exit(f'Notes file not found: {args.notes_file}')

    compute_sha256sums(stage)
    files = sorted(p for p in stage.iterdir() if p.is_file())
    title = args.title or f'NXUnbound {args.tag}'

    rel = find_release(args.repo, args.tag, title)
    if rel is None:
        subprocess.run([
            'gh', 'release', 'create', args.tag, '-R', args.repo,
            '--draft', '--title', title, '--notes-file', str(args.notes_file),
        ], check=True)
        rel = find_release(args.repo, args.tag, title)
        if rel is None:
            sys.exit(f'Could not locate newly created draft release for {args.tag}')
    rel_id = rel['id']
    upload_ref = rel.get('tag_name') or args.tag

    def get_uploaded():
        data = gh_json(f'repos/{args.repo}/releases/{rel_id}')
        return {a['name']: (a['size'], a['state']) for a in data.get('assets', [])}

    uploaded = get_uploaded()
    for p in files:
        sz = p.stat().st_size
        if uploaded.get(p.name) == (sz, 'uploaded'):
            print(f'SKIP (already uploaded): {p.name} ({sz} bytes)', flush=True)
            continue
        for attempt in range(1, args.retries + 1):
            print(f'UPLOADING [{attempt}/{args.retries}]: {p.name} ({sz / (1024 * 1024):.1f} MiB)...', flush=True)
            r = subprocess.run(
                ['gh', 'release', 'upload', upload_ref, str(p), '-R', args.repo, '--clobber'],
                capture_output=True, text=True,
            )
            if r.returncode == 0:
                print(f'OK: {p.name}', flush=True)
                break
            print(f'RETRY {attempt} failed for {p.name}: {r.stderr.strip()}', flush=True)
            time.sleep(4 * attempt)
        else:
            sys.exit(f'Failed to upload {p.name} after {args.retries} attempts')

    uploaded = get_uploaded()
    for p in files:
        sz = p.stat().st_size
        got = uploaded.get(p.name)
        if got != (sz, 'uploaded'):
            sys.exit(f'Asset verification mismatch for {p.name}: expected ({sz}, uploaded), got {got}')
    print(f'VERIFIED {len(files)}/{len(files)} assets on GitHub release {args.tag}', flush=True)

    if not args.draft:
        latest_flag = '--latest' if args.latest else '--latest=false'
        subprocess.run(
            ['gh', 'release', 'edit', upload_ref, '-R', args.repo, '--tag', args.tag, '--draft=false', latest_flag],
            check=True,
        )
        print(f'PUBLISHED: https://github.com/{args.repo}/releases/tag/{args.tag}', flush=True)
        if args.clean_stage:
            shutil.rmtree(stage)
            print(f'CLEANED stage directory: {stage}', flush=True)


if __name__ == '__main__':
    main()
