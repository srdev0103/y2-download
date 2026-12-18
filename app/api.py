"""The methods the web UI calls as window.pywebview.api.<name>(...).

Every public method returns {'ok': True, ...} or {'ok': False, 'error': message}.
Download progress is pushed to the page with window.y2.onTask(update).
"""
from __future__ import annotations

import functools
import json
import logging
import os
import subprocess
import threading
import time
from pathlib import Path

import webview

import capture
import config
import downloader
import engine
import media
import menubar
import native
import opacity

log = logging.getLogger(__name__)
MAX_PARALLEL_DOWNLOADS = 3


def _safe(method):
    @functools.wraps(method)
    def wrapper(self, *args):
        try:
            return {'ok': True, **(method(self, *args) or {})}
        except Exception as exc:
            log.exception('%s failed', method.__name__)
            return {'ok': False, 'error': downloader.friendly_error(exc)}
    return wrapper


class Api:
    def __init__(self):
        self._window = None
        self._settings = config.load_settings()
        downloader.cookies_browser = self._settings['cookies']
        self._tasks: dict[str, downloader.Task] = {}
        self._slots = threading.Semaphore(MAX_PARALLEL_DOWNLOADS)
        self._history = config.load_history()
        self._history_lock = threading.Lock()

    def _attach(self, window) -> None:
        self._window = window
        self._settings['opacity'] = opacity.clamp(self._settings['opacity'])
        window.events.before_show += self._before_show

    def _before_show(self) -> None:
        # Before the window first appears, so no share ever shows it.
        opacity.set_opacity(self._window, self._settings['opacity'], on_ui_thread=True)
        capture.set_hidden(self._window, self._settings['hide_from_capture'], on_ui_thread=True)
        menubar.install(self._window)
        native.fit_on_screen(self._window)

    def _reapply_capture(self) -> None:
        """Windows restyles the window when opacity crosses 100%: make sure it is still left out."""
        if self._settings['hide_from_capture']:
            capture.set_hidden(self._window, True, on_ui_thread=True)

    def _push(self, update: dict) -> None:
        if self._window:
            self._window.run_js(f'window.y2 && window.y2.onTask({json.dumps(update)})')

    # --- called from the page ------------------------------------------------------

    @_safe
    def get_state(self):
        log.info('Window ready (engine %s, ffmpeg %s)', engine.version(), config.find_ffmpeg())
        return {
            'folder': self._settings['folder'],
            'engine': engine.version(),
            'ffmpeg': bool(config.find_ffmpeg()),
            'cookies': self._settings['cookies'],
            'hide_from_capture': self._settings['hide_from_capture'],
            'opacity': self._settings['opacity'],
            'opacity_min': opacity.MIN_PERCENT,
            'platform': 'mac' if config.IS_MAC else 'windows' if config.IS_WINDOWS else 'linux',
        }

    @_safe
    def set_hide_from_capture(self, hidden):
        self._settings['hide_from_capture'] = bool(hidden)
        config.save_settings(self._settings)
        capture.set_hidden(self._window, bool(hidden))

    @_safe
    def set_opacity(self, percent, final=True):
        """Live while the slider moves (final=False); saved when it is let go."""
        level = opacity.clamp(percent)
        opacity.set_opacity(self._window, level, after_restyle=self._reapply_capture)
        if final:
            self._settings['opacity'] = level
            config.save_settings(self._settings)
        return {'opacity': level}

    @_safe
    def set_cookies(self, browser):
        if browser and browser not in downloader.BROWSERS:
            raise downloader.UserError('That browser is not supported.')
        self._settings['cookies'] = downloader.cookies_browser = browser or ''
        config.save_settings(self._settings)

    @_safe
    def start(self, text):
        text = (text or '').strip()
        if not text:
            raise downloader.UserError('Type a keyword or paste a video link first.')
        return downloader.resolve(text)

    @_safe
    def get_video(self, url):
        return {'video': downloader.inspect(url)}

    @_safe
    def preview(self, url):
        source = downloader.preview(url)
        if source is None:
            raise downloader.UserError("This video has no preview. You can still download it.")
        return {'src': media.stream_url(source['url'], source['headers'], f"preview.{source['ext']}",
                                        source['part_size'])}

    @_safe
    def play_file(self, path):
        if not path or not Path(path).is_file():
            raise downloader.UserError('The file was moved or deleted.')
        return {'src': media.file_url(path)}

    @_safe
    def download(self, url, option, meta=None):
        task = downloader.Task(url, option)
        if isinstance(meta, dict):
            task.meta = {k: str(meta[k]) for k in ('title', 'thumbnail', 'label') if isinstance(meta.get(k), (str, int, float))}
        self._tasks[task.id] = task
        threading.Thread(target=self._run, args=(task,), daemon=True).start()
        return {'id': task.id}

    @_safe
    def get_history(self):
        """Finished downloads, newest first; files that were moved or deleted are marked."""
        with self._history_lock:
            items = [dict(item) for item in self._history]
        for item in items:
            item['missing'] = not Path(item['path']).is_file()
        return {'items': items}

    @_safe
    def remove_history(self, task_id):
        """Takes one download off the list (the file stays where it is)."""
        with self._history_lock:
            self._history = [item for item in self._history if item.get('id') != task_id]
            config.save_history(self._history)

    @_safe
    def clear_history(self):
        with self._history_lock:
            self._history = []
            config.save_history(self._history)

    def _remember_download(self, task: downloader.Task, path: str) -> None:
        record = {
            'id': task.id, 'url': task.url, 'option': task.option, 'path': path, 'name': Path(path).name,
            'title': task.meta.get('title') or Path(path).stem, 'thumbnail': task.meta.get('thumbnail') or '',
            'label': task.meta.get('label') or '', 'finished': int(time.time()),
        }
        with self._history_lock:
            self._history = [record] + [item for item in self._history if item.get('id') != task.id]
            try:
                config.save_history(self._history)
            except OSError:
                log.exception('Could not save the download history')

    @_safe
    def cancel(self, task_id):
        if task := self._tasks.get(task_id):
            task.cancelled.set()

    @_safe
    def choose_folder(self):
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=self._settings['folder'])
        if chosen:
            folder = chosen[0] if isinstance(chosen, (list, tuple)) else chosen
            self._settings['folder'] = folder
            config.save_settings(self._settings)
        return {'folder': self._settings['folder']}

    @_safe
    def open_file(self, path):
        _open(path)

    @_safe
    def show_in_folder(self, path):
        if not Path(path).exists():
            raise downloader.UserError('The file was moved or deleted.')
        if config.IS_WINDOWS:
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        elif config.IS_MAC:
            subprocess.Popen(['open', '-R', path])
        else:
            _open(str(Path(path).parent))

    @_safe
    def update_engine(self):
        return engine.update()

    # --- background work -------------------------------------------------------------

    def _run(self, task: downloader.Task) -> None:
        def push(update):
            self._push({'id': task.id, **update})

        push({'status': 'queued'})
        with self._slots:
            if task.cancelled.is_set():
                push({'status': 'cancelled'})
                return
            push({'status': 'starting'})
            try:
                path = downloader.download(task, self._settings['folder'], push)
                self._remember_download(task, path)
                push({'status': 'done', 'path': path, 'name': Path(path).name})
            except downloader.DownloadCancelled:
                push({'status': 'cancelled'})
            except Exception as exc:
                log.exception('Download failed: %s', task.url)
                push({'status': 'error', 'error': downloader.friendly_error(exc)})
            finally:
                self._tasks.pop(task.id, None)


def _open(path: str) -> None:
    if config.IS_WINDOWS:
        os.startfile(path)  # noqa: S606
    elif config.IS_MAC:
        subprocess.Popen(['open', path])
    else:
        subprocess.Popen(['xdg-open', path])
