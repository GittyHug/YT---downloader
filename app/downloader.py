import os
import shutil
import sys

import yt_dlp
from yt_dlp.utils import download_range_func

# Video resolutions the window offers. "Best" means the highest quality available.
VIDEO_HEIGHTS = {"1080p": 1080, "720p": 720, "480p": 480, "Best": None}


def ffmpeg_folder():
    """
    Find a bundled ffmpeg.exe, so people don't have to install FFmpeg themselves.

    In the exe it looks next to the exe, then inside it. From source it looks in
    the project folder and its vendor folder. Returns None if nothing is found.
    """
    folders = []
    if getattr(sys, "frozen", False):
        folders += [os.path.dirname(sys.executable), getattr(sys, "_MEIPASS", "")]
    else:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        folders += [root, os.path.join(root, "vendor")]
    for folder in folders:
        if folder and os.path.isfile(os.path.join(folder, "ffmpeg.exe")):
            return folder
    return None


def ffmpeg_available() -> bool:
    """True if FFmpeg is bundled with the app or installed on the PC."""
    return ffmpeg_folder() is not None or shutil.which("ffmpeg") is not None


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


def video_format_selector(quality: str) -> str:
    """
    Tell yt-dlp which video and audio streams to fetch.

    For 1080p, 720p and 480p it prefers H.264 video with AAC sound, which plays
    everywhere and opens in video editors. "Best" takes the highest quality of
    any type, which can be a newer codec that some editors do not like.
    """
    height = VIDEO_HEIGHTS.get(quality)
    if height is None:
        return "bestvideo+bestaudio/best"
    cap = f"[height<={height}]"
    return (
        f"bestvideo{cap}[vcodec^=avc1]+bestaudio[ext=m4a]/"
        f"bestvideo{cap}[ext=mp4]+bestaudio[ext=m4a]/"
        f"bestvideo{cap}+bestaudio/best{cap}"
    )


def download_media(
    url,
    folder,
    mode="audio",
    fmt="mp3",
    quality="192",
    on_progress=None,
    on_status=None,
    on_stats=None,
    start=None,
    end=None,
):
    """
    Download audio or video from a YouTube link.

    mode is "audio" or "video".
    fmt is mp3, m4a or wav for audio, and mp4 or mkv for video.
    quality is the bitrate (like "192") for audio, or a resolution
        (like "1080p") for video.
    on_progress(percent): called with a number from 0 to 100.
    on_status(text): called with a short message.
    on_stats(dict): called with downloaded, total, speed, eta, index and count,
        so the window can show how much data has been used.
    start and end (in seconds) save only that part. Leave end as None to go
        to the end of the video.
    Raises an exception if anything fails, so the window can show it.
    """
    state = {"id": None, "finished": 0, "finished_bytes": 0}

    def hook(d):
        info = d.get("info_dict") or {}

        # A new video in a playlist starts counting from zero again.
        if info.get("id") != state["id"]:
            state.update(id=info.get("id"), finished=0, finished_bytes=0)

        # Video downloads come as two streams (picture and sound), joined at the end.
        streams = info.get("requested_formats") or [info]
        count = max(len(streams), 1)

        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            if total and on_progress:
                on_progress((state["finished"] + done / total) / count * 100)
            if on_stats:
                planned = sum(
                    (s.get("filesize") or s.get("filesize_approx") or 0) for s in streams
                )
                all_total = max(planned, state["finished_bytes"] + total) if total else planned
                on_stats(
                    {
                        "downloaded": state["finished_bytes"] + done,
                        "total": all_total,
                        "speed": d.get("speed"),
                        "eta": d.get("eta"),
                        "index": info.get("playlist_index"),
                        "count": info.get("n_entries"),
                    }
                )
            elif on_status:
                on_status("Downloading...")
        elif d["status"] == "finished":
            state["finished"] += 1
            state["finished_bytes"] += d.get("total_bytes") or d.get("downloaded_bytes") or 0
            if on_status and state["finished"] >= count:
                on_status(
                    "Converting audio..." if mode == "audio" else "Joining video and sound..."
                )

    if mode == "video":
        chosen_format = video_format_selector(quality)
        cover_art = False
        postprocessors = [
            {"key": "FFmpegVideoRemuxer", "preferedformat": fmt},
            {"key": "FFmpegMetadata", "add_metadata": True},
        ]
    else:
        chosen_format = "bestaudio/best"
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
        "format": chosen_format,
        "outtmpl": os.path.join(folder, name + ".%(ext)s"),
        "progress_hooks": [hook],
        "writethumbnail": cover_art,
        "postprocessors": postprocessors,
        "quiet": True,
        "remote_components": ["ejs:github"],
        "noprogress": True,
    }

    bundled = ffmpeg_folder()
    if bundled:
        options["ffmpeg_location"] = bundled

    if mode == "video":
        options["merge_output_format"] = fmt

    if trimming:
        stop_at = end if end is not None else float("inf")
        options["download_ranges"] = download_range_func(None, [(start or 0, stop_at)])
        options["force_keyframes_at_cuts"] = True  # cut exactly where you asked
        options["noplaylist"] = True

    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.download([url])