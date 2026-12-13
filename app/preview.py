import io
import urllib.request

import yt_dlp
from PIL import Image


def format_duration(seconds) -> str:
    """Turn 222 into 3:42, and 3725 into 1:02:05."""
    if not seconds:
        return ""
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_bytes(num) -> str:
    """Turn a byte count into something readable, like 42.5 MB."""
    num = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if num < 1024 or unit == "GB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num:.1f} GB"


def best_audio_size(info):
    """Estimate how many bytes the best audio-only stream will download."""
    candidates = []
    for f in info.get("formats") or []:
        if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none"):
            size = f.get("filesize") or f.get("filesize_approx")
            if size:
                candidates.append((f.get("abr") or 0, size))
    if not candidates:
        return None
    return max(candidates)[1]


def video_sizes(info):
    """
    Collect picture-only stream sizes by height, as two dicts:
    one for H.264 streams (what 1080p/720p/480p use) and one for any type (Best).
    """
    h264, anything = {}, {}
    for f in info.get("formats") or []:
        has_video = f.get("vcodec") not in (None, "none")
        has_audio = f.get("acodec") not in (None, "none")
        height = f.get("height")
        size = f.get("filesize") or f.get("filesize_approx")
        if not has_video or has_audio or not height or not size:
            continue
        anything[height] = max(anything.get(height, 0), size)
        if str(f.get("vcodec", "")).startswith("avc1"):
            h264[height] = max(h264.get(height, 0), size)
    return h264, anything


def video_size_estimate(data, quality):
    """Estimate the download size in bytes for a chosen resolution, or None if unknown."""
    audio = data.get("size") or 0
    if quality == "Best":
        pool, cap = data.get("video_any"), None
    else:
        pool = data.get("video_h264") or data.get("video_any")
        try:
            cap = int(str(quality).rstrip("p"))
        except ValueError:
            cap = None
    if not pool:
        return None
    heights = [h for h in pool if cap is None or h <= cap]
    if not heights:
        return None
    return pool[max(heights)] + audio


def thumbnail_url(video_id, fallback):
    """YouTube's hqdefault thumbnail is 480 wide, sharp enough for the big stage."""
    if video_id:
        return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    return fallback


def to_widescreen(image):
    """Cut off the black bars YouTube adds, so the picture is a clean 16:9."""
    width, height = image.size
    wanted = int(width * 9 / 16)
    if height > wanted:
        top = (height - wanted) // 2
        image = image.crop((0, top, width, top + wanted))
    return image


def fetch_image(url):
    """Download a picture and return it, or None if anything goes wrong."""
    if not url:
        return None
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=10) as response:
            picture = Image.open(io.BytesIO(response.read())).convert("RGB")
        return to_widescreen(picture)
    except Exception:
        return None


def fetch_preview(url: str) -> dict:
    """
    Look up a link without downloading it.

    Returns a dict with: title, channel, duration, count, size, image.
    count is 0 for a single video, or the number of videos for a playlist.
    size is the estimated audio download in bytes, or None if unknown.
    video_h264 and video_any map a height (like 1080) to the picture stream size.
    image is a Pillow image or None. Raises an exception if the lookup fails.
    """
    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "extract_flat": "in_playlist",
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("No information found for this link.")

    channel = info.get("uploader") or info.get("channel") or ""

    if info.get("_type") == "playlist":
        entries = [e for e in (info.get("entries") or []) if e]
        first_id = entries[0].get("id") if entries else None
        return {
            "title": info.get("title") or "Playlist",
            "channel": channel,
            "duration": "",
            "count": info.get("playlist_count") or len(entries),
            "size": None,
            "video_h264": {},
            "video_any": {},
            "image": fetch_image(thumbnail_url(first_id, None)),
        }

    video_h264, video_any = video_sizes(info)
    return {
        "title": info.get("title") or "Untitled video",
        "channel": channel,
        "duration": format_duration(info.get("duration")),
        "count": 0,
        "size": best_audio_size(info),
        "video_h264": video_h264,
        "video_any": video_any,
        "image": fetch_image(thumbnail_url(info.get("id"), info.get("thumbnail"))),
    }