# YT Downloader

A small Windows desktop app. Paste a YouTube link, see a preview, pick **Audio** or **Video**, and click Download.

![Screenshot](docs/screenshot.png)

## What it does

- **Audio or Video.** One switch at the top right. Audio gives MP3, M4A or WAV. Video gives MP4 or MKV.
- **Preview card.** Shows the thumbnail, title, channel, length and estimated download size before you download. The size updates when you change the quality or resolution.
- **Live data use.** While downloading, shows how many MB have come in, how many are needed, the speed, and the time left.
- **Audio quality.** 128, 192 or 320 kbps.
- **Video resolution.** 1080p, 720p, 480p or Best. The first three prefer H.264 video, which plays everywhere and opens in video editors. Best picks the highest quality available, which can be a newer codec that some editors do not support.
- **Cover art and tags.** MP3 and M4A files get the video's thumbnail, title and artist saved inside them. WAV can't hold cover art.
- **Trim.** Save only part of a video, for example from 0:42 to 1:30. Clips get their own file name.
- **Playlists.** Paste a playlist link and it downloads every video in it.
- **Clipboard auto-fill.** Copy a link, open the app, and it is already in the box.
- **Remembers** your folder, mode, format and quality.

## Use it responsibly

Only download content you own, Creative Commons videos, or anything you have permission to download. YouTube's terms do not allow downloading without permission.

## Download (Windows)

1. Go to the [latest release](https://github.com/GittyHug/YT---downloader/releases/latest) and download the zip.
2. Unzip it. Keep `YT Downloader.exe`, `ffmpeg.exe` and `ffprobe.exe` together in the same folder.
3. Double-click `YT Downloader.exe`. No Python and no FFmpeg install needed.

Windows may say **"Windows protected your PC"** because the app is not signed. Click **More info**, then **Run anyway**.

## Run from source

1. Install [Python](https://www.python.org/downloads/) 3.10 or newer. Tick **Add Python to PATH**.
2. Install FFmpeg. In a terminal run `winget install ffmpeg`, then close and reopen the terminal (restart VS Code if you use it).
3. In the project folder run:

```
pip install -r requirements.txt
```

## Run

```
python main.py
```

## Build the exe

```
pip install pyinstaller
pyinstaller --clean --onefile --windowed --collect-all customtkinter --icon assets/icon.ico --add-data "assets/icon.ico;assets" --name "YT Downloader" main.py
```

Your app appears in the `dist` folder. The exe does not carry FFmpeg inside it. The app looks for `ffmpeg.exe` next to itself first, then in a `vendor` folder, then on your PC's normal FFmpeg install.

To make a full release zip with FFmpeg included, put `ffmpeg.exe` and `ffprobe.exe` in a `vendor` folder and run:

```
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

The zip appears in the `release` folder.

## Good to know

- Video files are much bigger than audio, so watch the size shown on the preview card.
- Video downloads come as two parts (picture and sound), and FFmpeg joins them at the end, so there is a short wait after the meter fills.
- Trim works on one video at a time, and the meter stays still during a trim.

## When downloads stop working

YouTube changes often. Update the downloader library, then rebuild the exe:

```
pip install -U yt-dlp
```

## Project layout

```
main.py                 starts the app
app/gui.py              the window
app/downloader.py       yt-dlp and FFmpeg logic: audio, video, trim, cover art
app/preview.py          looks up title, thumbnail, length and sizes
app/validators.py       link and folder checks
app/settings.py         remembers your choices (saved in AppData)
assets/icon.ico         the app icon
build_release.ps1       builds the exe and packs the release zip
THIRD-PARTY-NOTICES.txt credits and licences for bundled parts
tests/                  simple tests
```

## Tests

```
python -m unittest discover tests
```

## Built with

[yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org/), [customtkinter](https://github.com/TomSchimansky/CustomTkinter), [Pillow](https://python-pillow.org/) and [mutagen](https://mutagen.readthedocs.io/).