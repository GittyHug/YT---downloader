# YT Audio Downloader

A small Windows desktop app. Paste a YouTube link, see a preview, click Download, and get an audio file with cover art.

![Screenshot](docs/screenshot.png)

## What it does

- **Preview card.** Shows the thumbnail, title, channel, length and estimated download size before you download.
- **Live data use.** While downloading, shows how many MB have come in, how many are needed, the speed, and the time left.
- **MP3, M4A or WAV**, with a quality choice (128, 192 or 320 kbps).
- **Cover art and tags.** MP3 and M4A files get the video's thumbnail, title and artist saved inside them. WAV can't hold cover art.
- **Trim.** Save only part of a video, for example from 0:42 to 1:30. Clips get their own file name.
- **Playlists.** Paste a playlist link and it downloads every video in it.
- **Clipboard auto-fill.** Copy a link, open the app, and it is already in the box.
- **Remembers** your folder, format and quality.

## Use it responsibly

Only download content you own, Creative Commons videos, or anything you have permission to download. YouTube's terms do not allow downloading without permission.

## Setup (once)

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
pyinstaller --onefile --windowed --collect-all customtkinter --icon assets/icon.ico --add-data "assets/icon.ico;assets" --name "YT Audio Downloader" main.py
```

Your app appears in the `dist` folder. FFmpeg still has to be installed on the PC, because the exe does not carry it.

## When downloads stop working

YouTube changes often. Update the downloader library, then rebuild the exe:

```
pip install -U yt-dlp
```

## Project layout

```
main.py                 starts the app
app/gui.py              the window
app/downloader.py       yt-dlp and FFmpeg logic, trim, cover art
app/preview.py          looks up title, thumbnail, length and size
app/validators.py       link and folder checks
app/settings.py         remembers your choices (saved in AppData)
assets/icon.ico         the app icon
tests/                  simple tests
```

## Tests

```
python -m unittest discover tests
```

## Built with

[yt-dlp](https://github.com/yt-dlp/yt-dlp), [FFmpeg](https://ffmpeg.org/), [customtkinter](https://github.com/TomSchimansky/CustomTkinter), [Pillow](https://python-pillow.org/) and [mutagen](https://mutagen.readthedocs.io/).