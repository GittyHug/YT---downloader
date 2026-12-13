import json
import os

DEFAULT_FOLDER = os.path.join(os.path.expanduser("~"), "Music", "YT Audio")

DEFAULTS = {
    "folder": DEFAULT_FOLDER,
    "format": "mp3",
    "quality": "192",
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


def save_settings(folder: str, fmt: str, quality: str = "192") -> None:
    """Remember the last folder, format and quality between runs."""
    try:
        path = settings_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"folder": folder, "format": fmt, "quality": quality}, f)
    except OSError:
        pass