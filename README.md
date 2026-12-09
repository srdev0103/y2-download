# Y2

A free, simple desktop app for Mac and Windows that downloads videos as **MP4** or audio as **MP3 / M4A**
from YouTube and many other video sites.

1. Type a keyword in the search box, or paste a video link.
2. Press **Start**. Pick the video you want from the results.
3. To make sure it's the right one, click ▶ on its picture to watch a preview in the app.
4. Choose **Video** or **Audio**, then click **Download** next to the quality you want.

Downloads run in the background (up to 3 at a time) and show progress, speed and time left.
When one finishes, click ▶ to play it in the app (the player also has **Open in default player**),
or 📁 to show it in its folder. Files go to your **Downloads** folder; click the folder button at the
top right to change it.

The preview plays at up to 720p (360p on YouTube), so it starts quickly; the download is still the
quality you pick. A few sites have no preview, and some downloaded files (AV1 or VP9 video on older
Macs, for example) can't play in the app. The player then says so, and **Open in default player** still
works.

**Hidden from screen sharing.** While you share your screen or record it (Zoom, Teams, Meet, OBS,
screenshots…), the Y2 window is left out of what others see, for as long as the share lasts.
You still see and use the app as usual: downloads keep running, nothing is closed, and the recording
app isn't touched. To share the app on purpose, untick **Hide from screen sharing** at the bottom of
the window. On Windows this needs Windows 10 version 2004 or later; older versions show a black box
where the window is.

**See-through window.** Drag the **Opacity** slider at the bottom of the window (30–100%) to make the
whole window see-through, for example to keep an eye on a video or a document behind it while a download
runs. The window still takes your clicks and typing as usual. The setting is remembered.

> For personal use. Only download videos you have the right to save, and respect each site's terms.

## Install on a Mac

Open `dist/Y2-mac-<chip>.dmg` and drag **Y2** into **Applications**. If you had the earlier
**Y2 Downloader** app, move it to the Trash: Y2 replaces it and keeps its settings.

If you copied the app from another Mac or downloaded it from GitHub, macOS will block it the first time,
because it isn't signed by an Apple developer. Either go to **System Settings → Privacy & Security** and
click **Open Anyway**, or run once in Terminal:

```bash
xattr -dr com.apple.quarantine "/Applications/Y2.app"
```

An app is built for the chip of the Mac that built it: `x86_64` runs on Intel Macs, `arm64` on Apple
Silicon (M1 and newer). Apple Silicon Macs can also run the Intel version.

## Install on Windows (10 or 11)

Run `Y2-Setup.exe` (or unzip `Y2-windows.zip` and run `Y2.exe`). The installer replaces an earlier
**Y2 Downloader** install, shortcuts included, and the app keeps its settings.
Windows SmartScreen may warn about an unknown publisher: click **More info → Run anyway**.

The app uses Microsoft Edge WebView2, which is built into Windows 11 and up-to-date Windows 10. If the
window stays blank, install the "Evergreen WebView2 Runtime" from Microsoft.

## Building the apps

A build has to happen on the system it is for: a Mac builds the Mac app, Windows builds the Windows app.
You need Python 3.11 or newer.

**Mac**

```bash
bash scripts/build_mac.sh          # makes dist/Y2.app and a .dmg
CHECK=1 bash scripts/build_mac.sh  # same, then tests the app (search + a small MP3 download)
```

**Windows**: double-click `scripts\build_windows.bat`, or run it in a terminal. It makes
`dist\Y2\Y2.exe` and a zip of that folder. If
[Inno Setup 6](https://jrsoftware.org/isinfo.php) is installed, it also makes `dist\Y2-Setup.exe`.

**No Windows PC?** Put this folder in a GitHub repository (it can be private), open the **Actions** tab,
choose **Build apps → Run workflow**. In about 10 minutes the run's **Artifacts** section has the Windows
installer and Mac DMGs for both Intel and Apple Silicon.

To check a finished app at any time, run it with `--check`, for example
`"dist/Y2.app/Contents/MacOS/Y2" --check` on a Mac.

## Run from source (no build)

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip ...
.venv/bin/python app/main.py                # Windows: .venv\Scripts\python app\main.py
```

## When downloads stop working

YouTube changes often, and the download engine ([yt-dlp](https://github.com/yt-dlp/yt-dlp)) usually
ships a fix within days.

- Click **Update engine** at the bottom of the window, then restart the app. This fetches the newest
  yt-dlp; no rebuild needed.
- If YouTube says to *confirm you're not a bot*, wait a while, or choose your browser under
  **Use login from** at the bottom right. The app then sends your YouTube login cookies from that browser
  with its requests. On a Mac, Chrome/Edge/Brave ask for Keychain access (click *Always Allow*), and
  Safari needs **Full Disk Access** for the app. On Windows, Firefox works best; close Chrome or Edge first
  if you pick them.

## Where things are kept

| What | Mac | Windows |
|---|---|---|
| Settings, log (`app.log`), engine updates | `~/Library/Application Support/Y2` | `%APPDATA%\Y2` |

Delete that folder to reset the app. (Up to version 1.0 the folder was called `Y2 Downloader`; the
app moves it over the first time it starts.) Start the app with `Y2_DEBUG=1` set to get a detailed log.

## How it is put together

| Part | Job |
|---|---|
| `app/web/` | The interface (HTML, CSS, JavaScript), shown in a native window by [pywebview](https://pywebview.flowrl.com) |
| `app/api.py` | The functions the interface calls; runs downloads in the background and reports progress |
| `app/media.py` | Local server the preview and the in-app player play from |
| `app/capture.py` | Leaves the window out of screen sharing, recordings and screenshots |
| `app/opacity.py` | The **Opacity** slider: draws the whole window see-through |
| `app/native.py` | Runs those window changes on the window's own thread |
| `app/downloader.py` | Search, format menu and downloads, using yt-dlp |
| `app/engine.py` | **Update engine**: fetches a newer yt-dlp and loads it in place of the built-in one |
| `app/config.py` | Folders, settings, and finding ffmpeg (merging and MP3) and Deno (needed by YouTube) |
| `y2downloader.spec` | PyInstaller recipe that packs Python, ffmpeg and Deno into the app |
| `scripts/` | Build scripts, Windows installer script, icon generator |
| `.github/workflows/build.yml` | Builds both apps on GitHub |
