import os

import yt_dlp
from yt_dlp.utils import download_range_func


def parse_time(text):
    """Turn 1:30, 1:02:05 or 90 into seconds. Returns None if it can't be read."""
    text = text.strip()
    if not text:
        return None
    try:
        parts = [float(p) for p in text.split(":")]
    except ValueError:
        return None
    if len(parts) > 3 or any(p < 0 for p in parts):
        return None
    seconds = 0.0
    for p in parts:
        seconds = seconds * 60 + p
    return seconds


def download_audio(
    url,
    folder,
    fmt="mp3",
    quality="192",
    on_progress=None,
    on_status=None,
    on_stats=None,
    start=None,
    end=None,
):
    """
    Download audio from a YouTube link and convert it.

    start and end (in seconds) save only that part of the video. Leave end as
    None to go to the end of the video.

    on_progress(percent): called with a number from 0 to 100.
    on_status(text): called with a short message.
    on_stats(dict): called with downloaded, total, speed, eta, index and count,
        so the window can show how much data has been used.
    Raises an exception if anything fails, so the window can show it.
    """

    def hook(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            if total and on_progress:
                on_progress(done / total * 100)
            if on_stats:
                info = d.get("info_dict") or {}
                on_stats(
                    {
                        "downloaded": done,
                        "total": total,
                        "speed": d.get("speed"),
                        "eta": d.get("eta"),
                        "index": info.get("playlist_index"),
                        "count": info.get("n_entries"),
                    }
                )
            elif on_status:
                on_status("Downloading...")
        elif d["status"] == "finished":
            if on_status:
                on_status("Converting audio...")

    postprocessors = [
        {
            "key": "FFmpegExtractAudio",
            "preferredcodec": fmt,
            "preferredquality": quality,
        }
    ]

    # Cover art and tags (title, artist) work for mp3 and m4a, but not for wav.
    cover_art = fmt in ("mp3", "m4a")
    if cover_art:
        postprocessors += [
            {"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"},
            {"key": "FFmpegMetadata", "add_metadata": True},
            {"key": "EmbedThumbnail"},
        ]

    # A clip gets its own file name, so it never replaces the full download.
    trimming = (start or 0) > 0 or end is not None
    name = "%(title)s"
    if trimming:
        stop = "end" if end is None else f"{int(end)}s"
        name += f" (clip {int(start or 0)}s-{stop})"

    options = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(folder, name + ".%(ext)s"),
        "progress_hooks": [hook],
        "writethumbnail": cover_art,
        "postprocessors": postprocessors,
        "quiet": True,
        "remote_components": ["ejs:github"],
        "noprogress": True,
    }

    if trimming:
        stop_at = end if end is not None else float("inf")
        options["download_ranges"] = download_range_func(None, [(start or 0, stop_at)])
        options["force_keyframes_at_cuts"] = True  # cut exactly where you asked
        options["noplaylist"] = True

    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])