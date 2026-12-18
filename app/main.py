"""Y2: search or paste a link, pick a format, download."""
import os
import sys

# A packaged Windows app has no console, and yt-dlp must never write to a missing stream.
for _stream in ('stdout', 'stderr'):
    if getattr(sys, _stream) is None:
        setattr(sys, _stream, open(os.devnull, 'w', encoding='utf-8'))

import config  # noqa: E402
import engine  # noqa: E402

config.setup_logging()
engine.activate()  # must run before anything imports yt_dlp

import webview  # noqa: E402

from api import Api  # noqa: E402
import menubar  # noqa: E402


def check() -> int:
    """`Y2 --check`: confirms a build can search, read formats and convert to MP3."""
    import tempfile
    import urllib.request

    import downloader
    import media

    ok = True
    lines = [f'engine   yt-dlp {engine.version()}']
    for name, path in (('ffmpeg', config.find_ffmpeg()), ('deno', config.find_deno())):
        lines.append(f'{name:8} {path or "MISSING"}')
        ok &= bool(path)
    try:
        lines.append(f'search   {len(downloader.search("me at the zoo"))} results')
        video = downloader.inspect('https://www.youtube.com/watch?v=jNQXAC9IVRw')
        lines.append(f'formats  {len(video["video"])} video, {len(video["audio"])} audio')
        with tempfile.TemporaryDirectory() as folder:
            task = downloader.Task(video['url'], video['audio'][-2])  # MP3 128 kbps
            path = downloader.download(task, folder, lambda update: None)
            lines.append(f'download {os.path.basename(path)} ({os.path.getsize(path)} bytes)')
            request = urllib.request.Request(media.file_url(path), headers={'Range': 'bytes=0-1'})
            with urllib.request.urlopen(request, timeout=10) as response:
                lines.append(f'player   serves the file (HTTP {response.status})')
                ok &= response.status == 206
    except Exception as exc:
        lines.append(f'FAILED   {exc}')
        ok = False
    lines.append('OK' if ok else 'PROBLEMS FOUND')
    report = '\n'.join(lines)
    print(report)
    (config.data_dir() / 'check.txt').write_text(report, encoding='utf-8')
    return 0 if ok else 1


def main() -> None:
    if '--check' in sys.argv:
        sys.exit(check())
    api = Api()
    window = webview.create_window(
        config.APP_NAME,
        url=str(config.resource_dir() / 'web' / 'index.html'),
        js_api=api,
        width=980,
        height=760,
        min_size=(400, 440),  # the page fits down to this; drag it smaller to keep it out of the way
        background_color='#F5F6FA',
        text_select=True,
    )
    api._attach(window)
    menubar.hide_from_dock()  # Mac: no Dock icon; the menu bar icon shows or quits Y2
    webview.start(debug=os.environ.get('Y2_DEBUG') == '1')


if __name__ == '__main__':
    main()
