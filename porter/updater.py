# SPDX-License-Identifier: GPL-3.0-only
"""Check GitHub Releases and download verified archives or data-only compatibility updates."""
import hashlib
import json
import os
import platform
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from porter import __version__, compat, config

CHANNELS = ('stable', 'prerelease')
OFFICIAL_REPO = 'ItsKorayYT/NXUnbound'
METADATA_NAME = 'nxunbound_compat.json'
METADATA_LIMIT = 4 * 1024 * 1024
INSTRUCTIONS = (
    'Close NXUnbound and extract the verified archive into a new folder. Open NXUnbound from that folder. '
    'On Linux, a downloaded AppImage needs executable permission. Your user data directory keeps the '
    'configuration, toolchains and signing key. Android saves stay with their installed games.'
)


def current_platform_tag():
    os_name = {'win32': 'windows', 'darwin': 'macos'}.get(sys.platform, 'linux')
    cpu = {'arm64': 'arm64', 'aarch64': 'arm64', 'x86_64': 'x64', 'amd64': 'x64'}.get(platform.machine().lower())
    return f'{os_name}-{cpu}' if cpu else ''


def normalize_repo(repo_or_url):
    """Normalize an owner/repo slug or a GitHub repository URL."""
    value = (repo_or_url or '').strip().rstrip('/')
    if not value:
        return ''
    match = re.fullmatch(r'https://github\.com/([^/]+/[^/]+?)(?:\.git|/releases)?', value, re.I)
    slug = match.group(1) if match else value
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+', slug) or slug.split('/')[1] in ('.', '..'):
        raise ValueError('Enter a GitHub repository as owner/repo or its HTTPS URL.')
    return slug


def _require_https(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username is not None:
        raise ValueError('Updates require HTTPS URLs without credentials.')
    return parsed


class _HttpsRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = _require_https(newurl)
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and (target.hostname or '').lower() != 'api.github.com':
            redirected.remove_header('Authorization')
        return redirected


def _open(url, accept, timeout):
    parsed = _require_https(url)
    headers = {'User-Agent': f'NXUnbound/{__version__}', 'Accept': accept}
    token = os.environ.get('GITHUB_TOKEN', '').strip()
    if token and (parsed.hostname or '').lower() == 'api.github.com':
        headers['Authorization'] = f'Bearer {token}'
    req = urllib.request.Request(url, headers=headers)
    return urllib.request.build_opener(_HttpsRedirect()).open(req, timeout=timeout)


def _http_get_bytes(url, accept='application/octet-stream', timeout=20, limit=METADATA_LIMIT):
    with _open(url, accept, timeout) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Update information exceeds the download size limit.')
    return data


def _asset_info(asset, repo, tag):
    name, url, digest = (asset.get(key, '') for key in ('name', 'browser_download_url', 'digest'))
    if not isinstance(name, str) or not isinstance(url, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]*', name):
        return None
    expected = f'/{repo}/releases/download/{tag}/{name}'
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != 'https' or parsed.netloc.lower() != 'github.com' or parsed.query or parsed.fragment
            or urllib.parse.unquote(parsed.path) != expected):
        return None
    match = re.fullmatch(r'sha256:([a-fA-F0-9]{64})', digest or '') if isinstance(digest, str) else None
    return dict(name=name, url=url, sha256=match.group(1).lower() if match else '', size=asset.get('size'))


def select_release(releases, current_version=__version__, channel='stable', platform_tag=None, repo=''):
    """Select desktop and metadata releases independently from the GitHub API response."""
    if not isinstance(releases, list):
        raise ValueError('GitHub returned an unexpected releases response.')
    channel = channel if channel in CHANNELS else 'stable'
    plat = platform_tag or current_platform_tag()
    current = compat.parse_version_tuple(current_version)
    available, metadata = [], []
    for release in releases:
        if not isinstance(release, dict) or release.get('draft'):
            continue
        tag = release.get('tag_name')
        if not isinstance(tag, str):
            continue
        assets = {}
        for raw in release.get('assets') or []:
            if isinstance(raw, dict) and (asset := _asset_info(raw, repo, tag)):
                assets[asset['name']] = asset
        if match := re.fullmatch(r'compat-(\d{4}\.\d{2}\.\d{2}-[1-9]\d*)', tag):
            if (asset := assets.get(METADATA_NAME)) and asset['sha256'] and not release.get('prerelease'):
                metadata.append((compat.database_version_key(match[1]), dict(asset, database_version=match[1])))
            continue
        try:
            version = compat.parse_version_tuple(tag)
        except ValueError:
            continue
        if channel == 'stable' and (release.get('prerelease') or not version[1]):
            continue
        available.append((version, tag, release, assets))

    result = dict(configured=True, repo=repo, channel=channel, current_version=current_version,
                  update_available=False, latest_version='', upgrade_instructions=INSTRUCTIONS,
                  compat_asset=max(metadata, key=lambda item: item[0])[1] if metadata else None)
    if not available:
        return dict(result, message=f'No desktop releases found on the {channel} channel.')
    version, tag, release, assets = max(available, key=lambda item: item[0])
    stem = f'nxunbound-v{tag.lstrip("vV")}-{plat}'
    asset = next((assets[name] for name in (stem + '.zip', stem + '.AppImage')
                  if plat and name in assets and assets[name]['sha256']), None)
    ver_tag = tag.lstrip('vV')
    installer_asset = next(
        (assets[name] for name in (f'NXUnboundInstaller-v{ver_tag}.apk', 'NXUnboundInstaller.apk')
         if name in assets and assets[name]['sha256']),
        next((a for name, a in assets.items()
              if name.startswith('NXUnboundInstaller') and name.endswith('.apk') and a['sha256']), None),
    )
    return dict(result, latest_version=ver_tag, published_at=release.get('published_at', ''),
                update_available=version > current, asset=asset, installer_asset=installer_asset,
                html_url=f'https://github.com/{repo}/releases/tag/{urllib.parse.quote(tag, safe="")}' if repo else '',
                changelog=(release.get('body') or '').strip())


def check_updates(repo='', channel='', current_version=__version__):
    cfg = config.load()
    raw = repo or cfg.get('update_repo') or os.environ.get('NXUNBOUND_UPDATE_REPO') or OFFICIAL_REPO
    chan = (channel or cfg.get('update_channel') or 'stable').strip().lower()
    result = dict(configured=bool(raw.strip()), repo=raw, channel=chan,
                  current_version=current_version, update_available=False)
    if not result['configured']:
        return dict(result, message='Set the official GitHub repository in Setup & Tools to check for updates.')
    try:
        slug = normalize_repo(raw)
        # GitHub returns recent published releases in creation order.
        url = f'https://api.github.com/repos/{slug}/releases?per_page=100'
        data = json.loads(_http_get_bytes(url, accept='application/vnd.github+json', timeout=15,
                                         limit=16 * 1024 * 1024))
        return select_release(data, current_version=current_version, channel=chan, repo=slug)
    except (ValueError, OSError) as exc:
        return dict(result, error=str(exc))


def _expected_sha256(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', value.strip()):
        raise ValueError('A valid SHA-256 checksum from the release is required.')
    return value.strip().lower()


def download_verified_release(asset_url, dest_dir, expected_sha256=''):
    """Stream the archive and expose it only after successful digest verification."""
    return _download_verified_asset(
        asset_url, dest_dir, expected_sha256,
        pattern=r'[A-Za-z0-9][A-Za-z0-9._+-]*\.(?:zip|AppImage)',
        type_error='The release asset must be a ZIP or AppImage archive.',
        overwrite=False,
    )


def download_verified_apk(asset_url, dest_dir, expected_sha256='', *, overwrite=True):
    """Stream an Android APK release asset and expose it only after SHA-256 verification."""
    return _download_verified_asset(
        asset_url, dest_dir, expected_sha256,
        pattern=r'[A-Za-z0-9][A-Za-z0-9._+-]*\.apk',
        type_error='The release asset must be an Android APK.',
        overwrite=overwrite,
    )


def _download_verified_asset(asset_url, dest_dir, expected_sha256, *, pattern, type_error, overwrite):
    expected = _expected_sha256(expected_sha256)
    url = _require_https(asset_url)
    name = urllib.parse.unquote(url.path.rsplit('/', 1)[-1])
    if not re.fullmatch(pattern, name, re.I):
        raise ValueError(type_error)
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    final = dest / name
    if final.exists() and not overwrite:
        raise FileExistsError(f'A file already exists at {final}. Choose another folder.')
    partial = None
    digest = hashlib.sha256()
    try:
        with tempfile.NamedTemporaryFile(dir=dest, prefix='.nxunbound-', suffix='.partial', delete=False) as out:
            partial = Path(out.name)
            with _open(asset_url, 'application/octet-stream', 120) as response:
                while chunk := response.read(1 << 16):
                    digest.update(chunk)
                    out.write(chunk)
        if digest.hexdigest() != expected:
            raise ValueError(f'SHA-256 verification failed for {name}.')
        if overwrite:
            partial.replace(final)
        elif os.name == 'nt':
            partial.rename(final)
        else:
            os.link(partial, final)
        return dict(file=str(final), sha256=expected, verified=True)
    finally:
        if partial:
            partial.unlink(missing_ok=True)


def apply_compat_metadata_bytes(raw_bytes, expected_sha256, current_runtime=__version__, *, expected_version=''):
    """Validate and atomically cache metadata together with its digest."""
    expected = _expected_sha256(expected_sha256)
    if len(raw_bytes) > METADATA_LIMIT or hashlib.sha256(raw_bytes).hexdigest() != expected:
        raise ValueError('Compatibility metadata failed size or SHA-256 verification.')
    payload = raw_bytes.decode('utf-8')
    data = compat.validate_compat_payload(json.loads(payload), current_runtime=current_runtime)
    version = data['database_version']
    if expected_version and version != expected_version:
        raise ValueError('Compatibility metadata version does not match its release tag.')
    dest = compat.user_compat_path()
    partial = None
    with dest.with_suffix('.lock').open('a+b') as lock:
        try:
            if os.name == 'nt':
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('Another compatibility update is in progress.') from exc
        installed = compat.load_nxunbound_db(current_runtime=current_runtime)
        if installed.get('sha256') and compat.database_version_key(version) <= compat.database_version_key(installed['database_version']):
            raise ValueError('Compatibility metadata is already current or newer.')
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=dest.parent, delete=False) as out:
                partial = Path(out.name)
                json.dump(dict(sha256=expected, payload=payload), out, ensure_ascii=False)
            partial.replace(dest)
        finally:
            if partial:
                partial.unlink(missing_ok=True)
    return dict(database_version=version, schema_version=data['schema_version'],
                entries=len(data['entries']), sha256=expected)


def update_compat_metadata(json_url, expected_sha256, current_runtime=__version__, *, expected_version=''):
    expected = _expected_sha256(expected_sha256)
    raw = _http_get_bytes(json_url, accept='application/json')
    return apply_compat_metadata_bytes(raw, expected, current_runtime, expected_version=expected_version)
