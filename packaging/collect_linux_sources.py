#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Collect the Linux x64 beta's pinned third-party source archives."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import ZipFile


LOCK = Path(__file__).with_name('linux-x64-requirements.txt')
NATIVE_LOCK = Path(__file__).with_name('linux-native-sources.json')
FIXED_SOURCES = (
    ('https://www.python.org/ftp/python/3.12.14/Python-3.12.14.tar.xz',
     '5c8462af5790baf43a321a1559dbe0db06d1be4300fb85fb53c40060668e548a'),
    ('https://download.qt.io/official_releases/qt/6.12/6.12.0/single/qt-everywhere-src-6.12.0.tar.xz',
     '98ff4f44bac6ec3e1e62ee2a4316ae0e3d15badb015d753cc0268a20db52f165'),
    ('https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/pyside-setup-everywhere-src-6.12.0.tar.xz',
     '099c1a597cf33c1b000e11cf68a0b82d216fb802bf81726efc720394f10c7751'),
)
QT_FOR_PYTHON = {'pyside6-essentials', 'shiboken6'}


def pypi_sources():
    for line in LOCK.read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        name, version = line.split('==', 1)
        if name.lower() in QT_FOR_PYTHON:
            continue
        req = Request(f'https://pypi.org/pypi/{name}/{version}/json', headers={'User-Agent': 'NXUnbound/0.5.0-rc2'})
        with urlopen(req, timeout=60) as response:
            release = json.load(response)
        sdist, = [entry for entry in release['urls'] if entry['packagetype'] == 'sdist']
        yield sdist['filename'], sdist['url'], sdist['digests']['sha256']


def fetch(name, url, expected, cache):
    path = cache / name
    if path.is_file():
        with path.open('rb') as source:
            if hashlib.file_digest(source, 'sha256').hexdigest() == expected:
                return path
    part = path.with_suffix(path.suffix + '.partial')
    checksum = hashlib.sha256()
    try:
        req = Request(url, headers={'User-Agent': 'NXUnbound/0.5.0-rc2'})
        with urlopen(req, timeout=120) as response, part.open('wb') as output:
            while chunk := response.read(1024 * 1024):
                checksum.update(chunk)
                output.write(chunk)
        if checksum.hexdigest() != expected:
            raise ValueError(f'SHA-256 mismatch for {path.name}')
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Third-party source ZIP')
    parser.add_argument('--cache', type=Path, required=True, help='Directory for source downloads')
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    native = json.loads(NATIVE_LOCK.read_text(encoding='utf-8'))
    fixed = [(url.rsplit('/', 1)[-1], url, digest) for url, digest in FIXED_SOURCES]
    pinned = [(row['file'], row['url'], row['sha256']) for row in native]
    sources = [(fetch(name, url, digest, args.cache), digest, url)
               for name, url, digest in (*fixed, *pypi_sources(), *pinned)]
    with ZipFile(args.output, 'w') as archive:
        for path, _, _ in sources:
            archive.write(path, path.name)
        archive.writestr('SHA256SUMS.txt', ''.join(f'{digest}  {path.name}\n' for path, digest, _ in sources))
        archive.writestr('SOURCE_URLS.txt', ''.join(f'{path.name}\t{url}\n' for path, _, url in sources))
        archive.write(LOCK, LOCK.name)
        archive.write(NATIVE_LOCK, NATIVE_LOCK.name)
        archive.write(LOCK.with_name('APPIMAGE_RUNTIME_LICENSE.txt'), 'APPIMAGE_RUNTIME_LICENSE.txt')
    print(f'{args.output} contains {len(sources)} verified upstream archives.')


if __name__ == '__main__':
    main()
