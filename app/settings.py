import json
import os

DEFAULT_FOLDER = os.path.join(os.path.expanduser("~"), "Music", "YT Audio")

DEFAULTS = {
    "folder": DEFAULT_FOLDER,
    "format": "mp3",
    "quality": "192",
    "mode": "audio",
    "video_format": "mp4",
    "video_quality": "1080p",
}


def settings_path() -> str:
    """Settings live in AppData, so the exe finds them no matter where it is launched from."""
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "YT Audio Downloader", "settings.json")


def load_settings() -> dict:
    """Load saved settings, falling back to defaults."""
    data = dict(DEFAULTS)
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            data.update(json.load(f))
    except (OSError, ValueError, TypeError):
        pass
    return data


def save_settings(
    folder: str,
    fmt: str,
    quality: str = "192",
    mode: str = "audio",
    video_format: str = "mp4",
    video_quality: str = "1080p",
) -> None:
    """Remember the folder, mode and the format and quality chosen for each mode."""
    try:
        path = settings_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "folder": folder,
                    "format": fmt,
                    "quality": quality,
                    "mode": mode,
                    "video_format": video_format,
                    "video_quality": video_quality,
                },
                f,
            )
    except OSError:
        pass