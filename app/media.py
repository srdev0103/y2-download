"""Lets the page play video: downloaded files from disk, and previews streamed from the site.

The page can't read files on disk, and a <video> element can't send the headers
a video site expects. So the app runs a small web server on 127.0.0.1, and a
player points at http://127.0.0.1:<port>/m/<token>/<name>. A token stands for
one file or one stream the app registered; nothing else is served, and tokens
are random, so other programs can't guess them. Range requests are passed on,
so the player can seek.
"""
from __future__ import annotations

import logging
import os
import re
import secrets
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger(__name__)

MAX_ENTRIES = 100
BLOCK = 64 * 1024
TYPES = {
    '.mp4': 'video/mp4', '.m4v': 'video/mp4', '.mov': 'video/quicktime', '.webm': 'video/webm',
    '.mkv': 'video/x-matroska', '.m4a': 'audio/mp4', '.mp3': 'audio/mpeg', '.opus': 'audio/ogg',
    '.ogg': 'audio/ogg', '.wav': 'audio/wav',
}
_CLIENT_GONE = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)

_entries: OrderedDict[str, dict] = OrderedDict()
_lock = threading.Lock()
_server: ThreadingHTTPServer | None = None


def file_url(path: str) -> str:
    """A link the page can play a file on disk from."""
    return _register({'path': path}, os.path.basename(path))


def stream_url(url: str, headers: dict, name: str, part_size: int | None = None) -> str:
    """A link the page can play a site's stream from, fetched with the headers it needs.
    part_size caps each request to the site (YouTube slows down bigger ones)."""
    return _register({'url': url, 'headers': headers, 'part': part_size}, name)


def _register(entry: dict, name: str) -> str:
    port = _start()
    token = secrets.token_urlsafe(18)
    with _lock:
        _entries[token] = entry
        while len(_entries) > MAX_ENTRIES:
            _entries.popitem(last=False)
    return f'http://127.0.0.1:{port}/m/{token}/{urllib.parse.quote(name)}'


def _start() -> int:
    global _server
    with _lock:
        if _server is None:
            _server = ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
            _server.daemon_threads = True
            threading.Thread(target=_server.serve_forever, name='media-server', daemon=True).start()
            log.info('Media server on port %s', _server.server_address[1])
        return _server.server_address[1]


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _parse_range(header: str | None, size: int) -> tuple[int, int] | None:
    """The first byte range of a Range header as (start, end), inclusive; None for the whole file.

    Raises ValueError when the range can't be satisfied."""
    match = re.match(r'\s*bytes=(\d*)-(\d*)', header or '')
    if not match or not (match.group(1) or match.group(2)):
        return None
    first, last = match.groups()
    if first:
        start, end = int(first), int(last) if last else size - 1
    else:  # the last N bytes
        start, end = max(0, size - int(last)), size - 1
    end = min(end, size - 1)
    if start > end or start >= size:
        raise ValueError('unsatisfiable range')
    return start, end


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def do_GET(self):
        self._serve(body=True)

    def do_HEAD(self):
        self._serve(body=False)

    def log_message(self, fmt, *args):
        log.debug('media: ' + fmt, *args)

    def _serve(self, body: bool) -> None:
        match = re.match(r'^/m/([\w-]+)(?:/|$)', self.path)
        with _lock:
            entry = _entries.get(match.group(1)) if match else None
        try:
            if entry is None:
                self._empty(404)
            elif 'path' in entry:
                self._send_file(entry['path'], body)
            else:
                self._relay(entry, body)
        except _CLIENT_GONE:
            pass  # the player stopped reading (it often does while seeking)

    def _empty(self, status: int, headers: dict | None = None) -> None:
        self.send_response(status)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def _send_file(self, path: str, body: bool) -> None:
        try:
            handle = open(path, 'rb')
        except OSError:
            self._empty(404)
            return
        with handle:
            size = os.fstat(handle.fileno()).st_size
            try:
                span = _parse_range(self.headers.get('Range'), size)
            except ValueError:
                self._empty(416, {'Content-Range': f'bytes */{size}'})
                return
            start, end = span or (0, size - 1)
            self.send_response(206 if span else 200)
            self.send_header('Content-Type', TYPES.get(os.path.splitext(path)[1].lower(), 'application/octet-stream'))
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(max(0, end - start + 1)))
            if span:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.end_headers()
            if not body:
                return
            handle.seek(start)
            left = end - start + 1
            while left > 0 and (chunk := handle.read(min(BLOCK, left))):
                self.wfile.write(chunk)
                left -= len(chunk)

    def _relay(self, entry: dict, body: bool) -> None:
        headers = dict(entry['headers'])
        wanted = self.headers.get('Range')
        # An open-ended range is asked for in parts (the player asks again for the rest).
        if wanted and entry.get('part') and (m := re.match(r'\s*bytes=(\d+)-\s*$', wanted)):
            start = int(m.group(1))
            wanted = f'bytes={start}-{start + entry["part"] - 1}'
        if wanted:
            headers['Range'] = wanted
        request = urllib.request.Request(entry['url'], headers=headers, method='GET' if body else 'HEAD')
        try:
            upstream = urllib.request.urlopen(request, timeout=20, context=_ssl_context())
        except urllib.error.HTTPError as exc:
            log.info('Preview stream refused: HTTP %s', exc.code)
            extra = {'Content-Range': exc.headers['Content-Range']} if exc.code == 416 and exc.headers.get('Content-Range') else {}
            self._empty(exc.code, extra)
            return
        except (urllib.error.URLError, OSError) as exc:
            log.info('Preview stream failed: %s', exc)
            self._empty(502)
            return
        with upstream:
            self.send_response(upstream.status)
            for key in ('Content-Type', 'Content-Length', 'Content-Range', 'Last-Modified'):
                if value := upstream.headers.get(key):
                    self.send_header(key, value)
            self.send_header('Accept-Ranges', 'bytes')
            if not upstream.headers.get('Content-Length'):
                self.close_connection = True
            self.end_headers()
            if body:
                while chunk := upstream.read(BLOCK):
                    self.wfile.write(chunk)
