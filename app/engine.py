"""Keeps the download engine (yt-dlp) current without rebuilding the app.

YouTube changes often, and yt-dlp ships fixes within days. The app carries the
yt-dlp it was built with. "Update engine" fetches the newest yt-dlp (plus the
matching yt-dlp-ejs solver) from PyPI into the user's data folder, and
activate() puts that copy ahead of the built-in one on the next launch.
"""
from __future__ import annotations

import importlib.util
import io
import json
import logging
import re
import shutil
import ssl
import sys
import urllib.request
import zipfile
from pathlib import Path

from config import data_dir

log = logging.getLogger(__name__)


def _engine_root() -> Path:
    return data_dir() / 'engine'


def _version_tuple(version: str | None) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r'\d+', version or ''))


def _read_version(package_dir: Path) -> str | None:
    try:
        text = (package_dir / 'version.py').read_text(encoding='utf-8')
    except OSError:
        return None
    match = re.search(r"__version__\s*=\s*'([^']+)'", text)
    return match.group(1) if match else None


def _builtin_version() -> str | None:
    """Version of the bundled yt-dlp, read from disk without importing it."""
    spec = importlib.util.find_spec('yt_dlp')
    for location in (spec.submodule_search_locations or []) if spec else []:
        if version := _read_version(Path(location)):
            return version
    return None


def activate() -> None:
    """Prefer a downloaded engine over the built-in one. Call before importing yt_dlp."""
    current = _engine_root() / 'current'
    downloaded = _read_version(current / 'yt_dlp')
    if not downloaded:
        return
    builtin = _builtin_version()
    if builtin and _version_tuple(builtin) >= _version_tuple(downloaded):
        return  # the app itself was rebuilt with the same or a newer engine
    sys.path.insert(0, str(current))
    try:
        import yt_dlp  # noqa: F401
        log.info('Using updated engine %s (built-in %s)', downloaded, builtin)
    except Exception:
        log.exception('Updated engine failed to load; falling back to the built-in one')
        sys.path.remove(str(current))
        for name in list(sys.modules):
            if name.split('.')[0] in ('yt_dlp', 'yt_dlp_ejs'):
                del sys.modules[name]


def version() -> str:
    from yt_dlp.version import __version__
    return __version__


# --- updating -------------------------------------------------------------------

def _fetch(url: str, timeout: int = 60) -> bytes:
    try:
        import certifi
        context = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        context = ssl.create_default_context()
    request = urllib.request.Request(url, headers={'User-Agent': 'y2-downloader-updater'})
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
        return response.read()


def _pypi(project: str, release: str | None = None) -> dict:
    path = f'{project}/{release}' if release else project
    return json.loads(_fetch(f'https://pypi.org/pypi/{path}/json'))


def _wheel_url(meta: dict) -> str:
    for file in meta['urls']:
        if file['packagetype'] == 'bdist_wheel' and file['filename'].endswith('-none-any.whl'):
            return file['url']
    raise RuntimeError(f"No pure-Python wheel for {meta['info']['name']} {meta['info']['version']}")


def _extract(wheel: bytes, package: str, dest: Path) -> None:
    with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
        for member in archive.namelist():
            parts = Path(member).parts
            if parts and parts[0] == package and '..' not in parts and not member.endswith('/'):
                target = dest.joinpath(*parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(member))


def update(force: bool = False) -> dict:
    """Download the newest engine. Returns {'updated': bool, 'version': str}."""
    running = version()
    meta = _pypi('yt-dlp')
    latest = meta['info']['version']
    if not force and _version_tuple(latest) <= _version_tuple(running):
        return {'updated': False, 'version': running}

    root = _engine_root()
    staging, current, old = root / 'staging', root / 'current', root / 'old'
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)

    _extract(_fetch(_wheel_url(meta)), 'yt_dlp', staging)
    for requirement in meta['info'].get('requires_dist') or []:
        if match := re.match(r'yt-dlp-ejs\s*==\s*([\w.]+)', requirement):
            _extract(_fetch(_wheel_url(_pypi('yt-dlp-ejs', match.group(1)))), 'yt_dlp_ejs', staging)
            break
    if not _read_version(staging / 'yt_dlp'):
        shutil.rmtree(staging, ignore_errors=True)
        raise RuntimeError('The downloaded engine looks incomplete. Please try again.')

    shutil.rmtree(old, ignore_errors=True)
    if current.exists():
        current.rename(old)
    staging.rename(current)
    shutil.rmtree(old, ignore_errors=True)
    installed = _read_version(current / 'yt_dlp') or latest
    log.info('Engine updated from %s to %s', running, installed)
    return {'updated': True, 'version': installed}
