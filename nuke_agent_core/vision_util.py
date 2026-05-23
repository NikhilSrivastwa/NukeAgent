"""
core/vision_util.py — Image path detection and base64 encoding for vision models.
"""
import base64
import os
import re
from typing import List

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff")

# Windows and Unix absolute/relative paths ending in image extensions
_IMAGE_PATH_RE = re.compile(
    r'(?:[A-Za-z]:[\\/]|\.{0,2}[\\/])?[\w\-. \\]+?'
    r'\.(?:png|jpe?g|webp|gif|bmp|tiff?)',
    re.IGNORECASE,
)

VISION_TRIGGER_RE = re.compile(
    r"\b(screenshot|screen\s*shot|look\s+at|analyze\s+(?:the\s+)?(?:comp|image|viewer)|"
    r"what\s+do\s+you\s+see|viewer|this\s+comp|my\s+comp)\b",
    re.IGNORECASE,
)


def extract_image_paths(text: str) -> List[str]:
    """Find image file paths mentioned in user text."""
    found: List[str] = []
    for match in _IMAGE_PATH_RE.finditer(text):
        candidate = match.group(0).strip().strip("\"'")
        if os.path.isfile(candidate):
            found.append(os.path.abspath(candidate))
    return list(dict.fromkeys(found))


def wants_viewer_capture(text: str) -> bool:
    return bool(VISION_TRIGGER_RE.search(text))


def encode_image_as_data_url(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    mime_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
        ".gif": "image/gif",
        ".bmp": "image/bmp",
        ".tif": "image/tiff",
        ".tiff": "image/tiff",
    }
    mime = mime_map.get(ext, "image/png")
    with open(path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode("ascii")
    return f"data:{mime};base64,{encoded}"
