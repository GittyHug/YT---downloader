import os
import re

YOUTUBE_PATTERN = re.compile(
    r"^(https?://)?(www\.|m\.|music\.)?"
    r"(youtube\.com|youtu\.be)/\S+$",
    re.IGNORECASE,
)


def is_youtube_link(url: str) -> bool:
    """Return True if the text looks like a YouTube link."""
    return bool(YOUTUBE_PATTERN.match(url.strip()))


def folder_is_writable(path: str) -> bool:
    """Return True if we can create the folder and write inside it."""
    try:
        os.makedirs(path, exist_ok=True)
        return os.access(path, os.W_OK)
    except OSError:
        return False