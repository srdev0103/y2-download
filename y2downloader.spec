# PyInstaller build recipe for Mac (.app) and Windows (.exe). Run it on the system you build for:
#     pyinstaller --noconfirm y2downloader.spec
# The scripts in scripts/ do this for you.
import shutil
import sys
from pathlib import Path

import deno
import imageio_ffmpeg
import yt_dlp

NAME = 'Y2'
VERSION = '1.1.0'
ROOT = Path(SPECPATH)
APP = ROOT / 'app'
SUFFIX = '.exe' if sys.platform == 'win32' else ''

# ffmpeg and deno ride along under plain names: the app looks for bin/ffmpeg and bin/deno.
vendor = ROOT / 'build' / 'vendor'
vendor.mkdir(parents=True, exist_ok=True)
helpers = []
for source, name in ((imageio_ffmpeg.get_ffmpeg_exe(), 'ffmpeg'), (deno.find_deno_bin(), 'deno')):
    target = vendor / f'{name}{SUFFIX}'
    shutil.copy2(source, target)
    helpers.append((str(target), 'bin'))

a = Analysis(
    [str(APP / 'main.py')],
    pathex=[str(APP)],
    binaries=helpers,
    datas=[
        (str(APP / 'web'), 'web'),
        # engine.py reads this to compare the built-in yt-dlp with a downloaded update
        (str(Path(yt_dlp.__file__).parent / 'version.py'), 'yt_dlp'),
    ],
    excludes=['tkinter', 'imageio_ffmpeg', 'deno', 'PIL', 'PyInstaller'],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    console=False,
    icon=str(ROOT / 'assets' / 'icon.png'),
)

coll = COLLECT(exe, a.binaries, a.datas, name=NAME)

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name=f'{NAME}.app',
        icon=str(ROOT / 'assets' / 'icon.png'),
        bundle_identifier='local.y2downloader',  # unchanged since it was "Y2 Downloader": keeps macOS permissions
        version=VERSION,
        info_plist={
            'CFBundleDisplayName': NAME,
            'NSHighResolutionCapable': True,
            'LSApplicationCategoryType': 'public.app-category.utilities',
            # No Dock icon: Y2 shows a menu bar icon instead (app/menubar.py).
            'LSUIElement': True,
            # The UI is served by pywebview from http://127.0.0.1; let WebKit load it.
            'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True},
        },
    )
