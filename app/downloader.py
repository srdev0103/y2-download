"""Search, inspect and download media with yt-dlp."""
from __future__ import annotations

import functools
import logging
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

import yt_dlp
from yt_dlp.utils import DownloadCancelled, DownloadError

import config

log = logging.getLogger('yt-dlp')

SEARCH_LIMIT = 15
MP3_BITRATES = (320, 256, 192, 128)
CACHE_SECONDS = 20 * 60  # extracted info is reused for downloads; YouTube links last ~6h
BROWSERS = ('chrome', 'edge', 'firefox', 'safari', 'brave')

# Browser whose cookies (your YouTube login) are sent along, or '' for none. Set from settings.
cookies_browser = ''


class UserError(Exception):
    """An error whose message is fit to show in the app."""


class _Log:
    def debug(self, msg):
        log.debug(msg)

    def info(self, msg):
        log.info(msg)

    def warning(self, msg):
        log.warning(msg)

    def error(self, msg):
        log.error(msg)


@functools.cache
def _tools() -> dict:
    tools = {'js_runtimes': config.js_runtimes()}
    if ffmpeg := config.find_ffmpeg():
        tools['ffmpeg_location'] = ffmpeg
    log.info('Tools: %s', tools)
    return tools


def _options(**extra) -> dict:
    options = {
        'quiet': True,
        'noprogress': True,
        'noplaylist': True,
        'socket_timeout': 20,
        'logger': _Log(),
        **_tools(),
        **extra,
    }
    if cookies_browser:
        options['cookiesfrombrowser'] = (cookies_browser,)
    return options


# --- errors -------------------------------------------------------------------------

def friendly_error(exc: BaseException) -> str:
    msg = re.sub(r'\x1b\[[0-9;]*m', '', str(exc)).strip()
    msg = re.sub(r'^ERROR:\s*', '', msg)
    msg = re.sub(r'^\[[\w:]+\]\s*[\w-]+:\s*', '', msg)
    low = msg.lower()
    if isinstance(exc, UserError):
        return msg
    if 'unsupported url' in low:
        return "This link isn't supported. Check the link, or search by keyword instead."
    if 'not a bot' in low or 'sign in to confirm' in low:
        return ("YouTube wants to confirm you're not a bot. Wait a few minutes and try again, "
                "or choose your browser under “Use login from” at the bottom right.")
    if 'cookie' in low and ('browser' in low or 'database' in low or 'decrypt' in low):
        return ("Couldn't read your browser's login. Close that browser and try again, "
                "or pick another one under “Use login from” (Firefox works best).")
    if 'private video' in low:
        return 'This video is private.'
    if 'age' in low and ('sign in' in low or 'restricted' in low):
        return 'This video is age-restricted and needs a signed-in account.'
    if 'video unavailable' in low or 'not available' in low and 'format' not in low:
        return 'This video is unavailable.'
    if any(s in low for s in ('getaddrinfo', 'nodename nor servname', 'name resolution', 'timed out',
                              'network is unreachable', 'connection refused', 'connection reset')):
        return "Couldn't connect. Check your internet connection and try again."
    if any(s in low for s in ('http error 403', 'nsig', 'signature', 'challenge', 'requested format')):
        return ("The site refused this download. Click “Update engine” at the bottom, "
                "restart the app, and try again.")
    return msg.splitlines()[0][:300] if msg else 'Something went wrong. Please try again.'


# --- search & inspect -----------------------------------------------------------------

_URL = re.compile(r'^(?:https?://\S+|(?:[\w-]+\.)+[a-z]{2,}/\S*)$', re.I)


def looks_like_url(text: str) -> bool:
    return bool(_URL.match(text))


def _is_youtube(info: dict) -> bool:
    return 'youtube' in (info.get('ie_key') or info.get('extractor_key') or '').lower()


def _list_thumbnail(entry: dict) -> str | None:
    if _is_youtube(entry) and entry.get('id'):
        return f"https://i.ytimg.com/vi/{entry['id']}/mqdefault.jpg"
    if entry.get('thumbnail'):
        return entry['thumbnail']
    thumbs = [t for t in entry.get('thumbnails') or [] if t.get('url')]
    return thumbs[-1]['url'] if thumbs else None


def _entry(entry: dict) -> dict:
    url = entry.get('webpage_url') or entry.get('url')
    if _is_youtube(entry) and entry.get('id') and not str(url).startswith('http'):
        url = f"https://www.youtube.com/watch?v={entry['id']}"
    return {
        'url': url,
        'title': entry.get('title') or 'Untitled',
        'channel': entry.get('channel') or entry.get('uploader') or '',
        'duration': entry.get('duration'),
        'views': entry.get('view_count'),
        'thumbnail': _list_thumbnail(entry),
        'live': entry.get('live_status') == 'is_live',
    }


_cache: dict[str, tuple[float, dict]] = {}
_cache_lock = threading.Lock()


def _remember(info: dict, *urls: str) -> None:
    now = time.monotonic()
    with _cache_lock:
        for key in [k for k, (t, _) in _cache.items() if now - t > CACHE_SECONDS]:
            del _cache[key]
        for url in filter(None, urls):
            _cache[url] = (now, info)


def _recall(url: str) -> dict | None:
    with _cache_lock:
        hit = _cache.get(url)
    return hit[1] if hit and time.monotonic() - hit[0] < CACHE_SECONDS else None


def search(query: str) -> list[dict]:
    with yt_dlp.YoutubeDL(_options(extract_flat='in_playlist')) as ydl:
        info = ydl.extract_info(f'ytsearch{SEARCH_LIMIT}:{query}', download=False)
    return [_entry(e) for e in info.get('entries') or [] if e]


def resolve(text: str) -> dict:
    """What the Start button does: search a keyword, or open a link."""
    text = text.strip()
    if not looks_like_url(text):
        return {'kind': 'list', 'title': f'Results for “{text}”', 'items': search(text)}
    url = text if re.match(r'https?://', text, re.I) else f'https://{text}'
    with yt_dlp.YoutubeDL(_options(extract_flat='in_playlist')) as ydl:
        info = ydl.extract_info(url, download=False)
    if info.get('_type') in ('playlist', 'multi_video') or info.get('entries') is not None:
        items = [_entry(e) for e in info.get('entries') or [] if e]
        if not items:
            raise UserError('This playlist is empty or private.')
        return {'kind': 'list', 'title': info.get('title') or 'Playlist', 'items': items}
    return {'kind': 'video', 'video': _describe(info, url)}


def inspect(url: str) -> dict:
    """Full details and download options for one video."""
    info = _recall(url)
    if info is None:
        with yt_dlp.YoutubeDL(_options()) as ydl:
            info = ydl.extract_info(url, download=False)
    return _describe(info, url)


# --- building the format menu ---------------------------------------------------------

def _is_video(f: dict) -> bool:
    return f.get('vcodec') != 'none' and bool(f.get('height') or f.get('width')) and f.get('ext') != 'mhtml'


def _is_audio(f: dict) -> bool:
    return f.get('vcodec') == 'none' and f.get('acodec') not in (None, 'none')


def _has_audio(f: dict) -> bool:
    return f.get('acodec') not in (None, 'none')


def _is_drc(f: dict) -> bool:
    return 'drc' in str(f.get('format_id', '')).lower()


_LADDER = (144, 240, 360, 480, 720, 1080, 1440, 2160, 4320)


def _quality(f: dict) -> int:
    """The familiar '1080p'-style number, also for widescreen films and portrait Shorts."""
    if match := re.match(r'(\d{3,4})p', f.get('format_note') or ''):
        return int(match.group(1))
    w, h = f.get('width'), f.get('height')
    if not (w and h):
        return h or w or 0
    size = max(min(w, h), max(w, h) * 9 / 16) * 1.03
    return max((rung for rung in _LADDER if rung <= size), default=min(w, h))


def _codec_name(f: dict) -> str:
    codec = (f.get('vcodec') or '').lower()
    return 'VP9' if codec.startswith(('vp9', 'vp09')) else 'AV1' if codec.startswith('av01') \
        else 'HEVC' if codec.startswith(('hev', 'hvc', 'h265')) else ''


def _codec_rank(f: dict) -> int:
    """Prefer H.264: it plays in QuickTime, Windows Media Player and on every phone."""
    codec = (f.get('vcodec') or '').lower()
    if codec.startswith(('avc', 'h264')):
        return 3
    if codec.startswith(('vp9', 'vp09')):
        return 2
    if codec.startswith('av01'):
        return 1
    return 0


def _size(f: dict | None, duration: float | None) -> int | None:
    if not f:
        return None
    size = f.get('filesize') or f.get('filesize_approx')
    if not size and f.get('tbr') and duration:
        size = f['tbr'] * 125 * duration
    return int(size) if size else None


def _video_tag(quality: int) -> str:
    return '8K' if quality >= 4320 else '4K' if quality >= 2160 else '2K' if quality >= 1440 \
        else 'HD' if quality >= 720 else ''


def _describe(info: dict, url: str) -> dict:
    if info.get('live_status') in ('is_live', 'is_upcoming'):
        raise UserError("Live streams can't be downloaded until they have ended.")
    page_url = info.get('webpage_url') or url
    _remember(info, url, page_url)

    formats = info.get('formats') or [info]
    duration = info.get('duration')
    audio_only = [f for f in formats if _is_audio(f) and not _is_drc(f)]
    best_audio = max(audio_only, key=lambda f: f.get('abr') or f.get('tbr') or 0, default=None)
    aac = [f for f in audio_only if (f.get('acodec') or '').startswith('mp4a')]
    best_aac = max(aac, key=lambda f: f.get('abr') or f.get('tbr') or 0, default=None)
    merge_audio = best_aac or best_audio

    by_quality: dict[int, list[dict]] = {}
    for f in formats:
        if _is_video(f) and not _is_drc(f):
            by_quality.setdefault(_quality(f), []).append(f)

    video = []
    for quality in sorted(by_quality, reverse=True):
        pick = max(by_quality[quality], key=lambda f: (
            _codec_rank(f), f.get('protocol') == 'https', not (_has_audio(f) and merge_audio),
            f.get('fps') or 0, f.get('tbr') or 0))
        size = _size(pick, duration)
        if _has_audio(pick) or not merge_audio:
            selector, ext = f"{pick['format_id']}/b", (pick.get('ext') or 'mp4')
        else:
            selector, ext = f"{pick['format_id']}+{merge_audio['format_id']}/bv*+ba/b", 'mp4'
            if size and (audio_size := _size(merge_audio, duration)):
                size += audio_size
        video.append({
            'kind': 'video', 'quality': quality, 'label': f'{quality}p', 'tag': _video_tag(quality),
            'fps': round(pick['fps']) if (pick.get('fps') or 0) > 30 else None,
            'codec_note': _codec_name(pick), 'ext': ext.upper(), 'size': size, 'format': selector,
        })

    audio_source = best_audio['format_id'] + '/ba/b' if best_audio else 'ba/b'
    audio = [{
        'kind': 'audio', 'codec': 'mp3', 'bitrate': kbps, 'label': f'{kbps} kbps',
        'tag': 'Best' if kbps == MP3_BITRATES[0] else '', 'ext': 'MP3',
        'size': int(duration * kbps * 125) if duration else None, 'format': audio_source,
    } for kbps in MP3_BITRATES]
    if best_aac or best_audio:
        source = best_aac or best_audio
        abr = source.get('abr') or source.get('tbr')
        audio.append({
            'kind': 'audio', 'codec': 'm4a', 'bitrate': None,
            'label': f'{round(abr)} kbps' if abr else 'Original', 'tag': 'Original', 'ext': 'M4A',
            'size': _size(source, duration),
            'format': f"{source['format_id']}/ba[acodec^=mp4a]/ba/b",
        })

    thumbnail = info.get('thumbnail')
    if _is_youtube(info) and info.get('id'):
        thumbnail = f"https://i.ytimg.com/vi/{info['id']}/mqdefault.jpg"
    return {
        'url': page_url,
        'title': info.get('title') or 'Untitled',
        'channel': info.get('channel') or info.get('uploader') or '',
        'duration': duration,
        'views': info.get('view_count'),
        'thumbnail': thumbnail,
        'preview': _preview_format(info) is not None,
        'video': video,
        'audio': audio,
    }


# --- preview ------------------------------------------------------------------------------

PREVIEW_MAX_QUALITY = 720
_PLAYABLE = ('mp4', 'm4v', 'webm', 'mov')


def _preview_format(info: dict) -> dict | None:
    """The stream to watch in the app: one file with both picture and sound, that a web view
    plays (MP4 first), fetched over plain HTTP(S), at most 720p if there is a choice."""
    candidates = [
        f for f in info.get('formats') or [info]
        if f.get('url') and _is_video(f) and _has_audio(f) and not f.get('has_drm')
        and f.get('protocol') in ('http', 'https') and f.get('ext') in _PLAYABLE
    ]
    if not candidates:
        return None

    def rank(f):
        quality = _quality(f)
        small = quality <= PREVIEW_MAX_QUALITY
        return small, f.get('ext') == 'mp4', _codec_rank(f), quality if small else -quality, f.get('tbr') or 0

    return max(candidates, key=rank)


def _cookie_header(cookies: str | None) -> str:
    """yt-dlp keeps a format's cookies as 'a=1; Domain=…; Path=/; b=2; …' (already only those for
    its URL). A request wants just 'a=1; b=2'."""
    attributes = ('domain=', 'path=', 'expires=', 'version=', 'max-age=')
    pairs = [part for part in (cookies or '').split('; ')
             if '=' in part and not part.lower().startswith(attributes)]
    return '; '.join(pairs)


def preview(url: str) -> dict | None:
    """Where to fetch a video's preview from: {'url', 'headers', 'ext', 'part_size'}, or None."""
    info = _recall(url)
    if info is None:
        with yt_dlp.YoutubeDL(_options()) as ydl:
            info = ydl.extract_info(url, download=False)
        _remember(info, url, info.get('webpage_url'))
    f = _preview_format(info)
    if f is None:
        return None
    headers = dict(f.get('http_headers') or {})
    if cookie := _cookie_header(f.get('cookies')):
        headers['Cookie'] = cookie
    return {
        'url': f['url'],
        'headers': headers,
        'ext': f.get('ext') or 'mp4',
        'part_size': (f.get('downloader_options') or {}).get('http_chunk_size'),
    }


# --- downloading ------------------------------------------------------------------------

class Task:
    def __init__(self, url: str, option: dict):
        self.id = uuid.uuid4().hex[:12]
        self.url = url
        self.option = option
        self.cancelled = threading.Event()
        self.partials: set[str] = set()
        self.meta: dict = {}  # title, thumbnail and label, for the download history


def _options_for(option: dict) -> dict:
    name = '%(title).150B'
    metadata = {'key': 'FFmpegMetadata', 'add_metadata': True}
    if option['kind'] == 'audio':
        convert = {'key': 'FFmpegExtractAudio', 'preferredcodec': option['codec']}
        if option.get('bitrate'):
            convert['preferredquality'] = str(option['bitrate'])
        return {
            'format': option['format'],
            'outtmpl': {'default': f'{name}.%(ext)s'},
            'postprocessors': [convert, metadata],
        }
    return {
        'format': option['format'],
        'format_sort': [f"res:{option['quality']}", '+codec:avc:m4a'],
        'merge_output_format': 'mp4',
        'outtmpl': {'default': f"{name} ({option['label']}).%(ext)s"},
        'postprocessors': [metadata],
    }


def download(task: Task, folder: str, emit: Callable[[dict], None]) -> str:
    """Download one option of one video. Calls emit() with progress; returns the file path."""
    option = task.option
    # A video option's size covers both streams it downloads; an audio option's size is the
    # converted file's, not what is downloaded, so audio progress uses the stream's own size.
    expected = (option.get('size') or 0) if option['kind'] == 'video' else 0
    state = {'done': 0, 'last': 0.0}

    def on_progress(d):
        if task.cancelled.is_set():
            raise DownloadCancelled('Cancelled')
        if d.get('tmpfilename'):
            task.partials.add(d['tmpfilename'])
        if d['status'] == 'finished':
            state['done'] += d.get('total_bytes') or d.get('downloaded_bytes') or 0
            return
        if d['status'] != 'downloading':
            return
        now = time.monotonic()
        if now - state['last'] < 0.25:
            return
        state['last'] = now
        got = d.get('downloaded_bytes') or 0
        total = max(expected, state['done'] + (d.get('total_bytes') or d.get('total_bytes_estimate') or 0))
        done = state['done'] + got
        speed = d.get('speed')
        emit({
            'status': 'downloading',
            'percent': min(done / total * 100, 99.5) if total else None,
            'downloaded': done, 'total': total or None, 'speed': speed,
            'eta': (total - done) / speed if total and speed else d.get('eta'),
        })

    def on_postprocess(d):
        if d['status'] != 'started':
            return
        step = d.get('postprocessor') or ''
        if 'Merger' in step:
            emit({'status': 'processing', 'stage': 'Merging video and audio…'})
        elif 'ExtractAudio' in step:
            emit({'status': 'processing', 'stage': f"Converting to {option['ext']}…"})

    opts = _options(
        paths={'home': folder},
        windowsfilenames=True,
        progress_hooks=[on_progress],
        postprocessor_hooks=[on_postprocess],
        **_options_for(option),
    )
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            cached = _recall(task.url)
            info = None
            if cached:
                try:
                    # Same path as yt-dlp's --load-info-json: skips a second page extraction.
                    info = ydl.process_ie_result(ydl.sanitize_info(cached, True), download=True)
                except DownloadError:
                    if task.cancelled.is_set():
                        raise
                    log.warning('Cached info failed; extracting again')
            if info is None:
                info = ydl.extract_info(task.url, download=True)
    except (DownloadCancelled, DownloadError) as exc:
        if task.cancelled.is_set():
            _remove_partials(task)
            raise DownloadCancelled('Cancelled') from exc
        raise
    downloads = info.get('requested_downloads') or [info]
    return downloads[-1].get('filepath') or downloads[-1].get('_filename') or folder


def _remove_partials(task: Task) -> None:
    for name in task.partials:
        for path in (Path(name), Path(name + '.ytdl'), Path(re.sub(r'\.part$', '', name))):
            if path.suffix in ('.part', '.ytdl') or re.search(r'\.f[\w-]+\.\w+$', path.name):
                path.unlink(missing_ok=True)
