"""The teacher's own branding: college, course, name and logo. The app saves it; the skill uses it too."""
import json
from pathlib import Path

from PIL import Image

FOLDER = Path.home() / "Library/Application Support/NRVL_NotesMaker"
FIELDS = ("college", "course", "teacher")
LOGO = "brand-logo.png"  # its name inside a notes folder's images


def logo():
    path = FOLDER / LOGO
    return path if path.is_file() else None


def load():
    try:
        saved = json.loads((FOLDER / "brand.json").read_text("utf-8"))
        return {k: str(saved.get(k, "")) for k in FIELDS}
    except (OSError, ValueError, AttributeError):
        return dict.fromkeys(FIELDS, "")


def save(values, image=None, remove_logo=False):
    """image: an open file. Raises ValueError with a message for the user when it is not a usable picture."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    if image:
        try:
            im = Image.open(image, formats=("PNG", "JPEG"))
            im.thumbnail((900, 400))
            im.convert("RGBA").save(FOLDER / LOGO)  # a fresh copy also drops hidden details such as location
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise ValueError("This logo could not be read. Use a PNG or JPG picture.") from None
    elif remove_logo:
        (FOLDER / LOGO).unlink(missing_ok=True)
    clean = {k: " ".join(str(values.get(k, "")).split())[:120] for k in FIELDS}
    (FOLDER / "brand.json").write_text(json.dumps(clean, ensure_ascii=False), encoding="utf-8")
