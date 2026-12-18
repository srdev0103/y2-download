"""App folders, saved settings, and the helper programs (ffmpeg, deno) the app needs."""
from __future__ import annotations

import json
import logging
import os
import shutil
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = 'Y2'
OLD_APP_NAME = 'Y2 Downloader'  # the app's name up to 1.0; its data folder is moved over once
IS_WINDOWS = os.name == 'nt'
IS_MAC = sys.platform == 'darwin'
FROZEN = getattr(sys, 'frozen', False)


def resource_dir() -> Path:
    """Folder holding web/ and bin/: the bundle when packaged, else the source folder."""
    if FROZEN:
        return Path(getattr(sys, '_MEIPASS', Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    """Per-user folder for settings, logs and engine updates."""
    if IS_WINDOWS:
        base = Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming')
    elif IS_MAC:
        base = Path.home() / 'Library' / 'Application Support'
    else:
        base = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
    path = base / APP_NAME
    if not path.exists():
        _adopt_old_data(base / OLD_APP_NAME, path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _adopt_old_data(old: Path, new: Path) -> None:
    """Keep the settings, log and engine update of the app from before it was renamed."""
    if not old.is_dir():
        return
    try:
        old.rename(new)
    except OSError:  # the old app is still running (Windows keeps its log open): take the settings
        try:
            new.mkdir(parents=True, exist_ok=True)
            shutil.copy2(old / 'settings.json', new / 'settings.json')
        except OSError:
            pass


def setup_logging() -> None:
    handler = RotatingFileHandler(data_dir() / 'app.log', maxBytes=1_000_000, backupCount=1, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s: %(message)s'))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if os.environ.get('Y2_DEBUG') == '1' else logging.INFO)


# --- settings ---------------------------------------------------------------

def default_download_dir() -> str:
    downloads = Path.home() / 'Downloads'
    return str(downloads if downloads.is_dir() else Path.home())


def load_settings() -> dict:
    settings = {'folder': default_download_dir(), 'cookies': '', 'hide_from_capture': True, 'opacity': 100}
    try:
        saved = json.loads((data_dir() / 'settings.json').read_text(encoding='utf-8'))
        settings.update({k: v for k, v in saved.items() if k in settings})
    except (OSError, ValueError):
        pass
    if not Path(settings['folder']).is_dir():
        settings['folder'] = default_download_dir()
    return settings


def save_settings(settings: dict) -> None:
    (data_dir() / 'settings.json').write_text(json.dumps(settings, indent=2), encoding='utf-8')


# --- download history ----------------------------------------------------------

HISTORY_MAX = 300


def load_history() -> list[dict]:
    """Finished downloads, newest first (kept between runs of the app)."""
    try:
        data = json.loads((data_dir() / 'history.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [item for item in data if isinstance(item, dict) and item.get('id') and item.get('path')] if isinstance(data, list) else []


def save_history(items: list[dict]) -> None:
    (data_dir() / 'history.json').write_text(json.dumps(items[:HISTORY_MAX], indent=1), encoding='utf-8')


# --- helper programs -----------------------------------------------------------

def _exe(name: str) -> str:
    return name + ('.exe' if IS_WINDOWS else '')


def _bundled(name: str) -> str | None:
    """A program shipped inside the packaged app (see y2downloader.spec)."""
    path = resource_dir() / 'bin' / _exe(name)
    if path.is_file():
        if not IS_WINDOWS and not os.access(path, os.X_OK):
            path.chmod(0o755)
        return str(path)
    return None


def find_ffmpeg() -> str | None:
    """ffmpeg merges video+audio and converts to MP3."""
    if path := _bundled('ffmpeg'):
        return path
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which('ffmpeg')


def find_deno() -> str | None:
    """deno runs YouTube's player JavaScript, which yt-dlp needs for most formats."""
    if path := _bundled('deno'):
        return path
    try:
        import deno
        return deno.find_deno_bin()
    except Exception:
        return shutil.which('deno')


def js_runtimes() -> dict:
    if path := find_deno():
        return {'deno': {'path': path}}
    for name in ('node', 'bun'):
        if path := shutil.which(name):
            return {name: {'path': path}}
    return {'deno': {}}
