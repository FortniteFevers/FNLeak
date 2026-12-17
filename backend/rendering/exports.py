"""Save a merger export without accepting a client-supplied filesystem path."""
import io
from base64 import b64decode
from binascii import Error as Base64Error
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from uuid import uuid4
import webbrowser

from PIL import Image, UnidentifiedImageError

from backend import ROOT
from backend.cosmetics import service as cosmetics


def save_merge(body, *, map_image=False):
    try:
        with Image.open(io.BytesIO(body)) as image:
            suffix = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}.get(image.format)
            if not suffix or (map_image and suffix != "png") or image.width * image.height > 25_000_000:
                raise ValueError("Unsupported image or dimensions.")
            image.verify()
    except (UnidentifiedImageError, SyntaxError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid image.") from exc
    folder = ROOT / "merged"
    if map_image:
        folder /= "maps"
    folder.mkdir(parents=True, exist_ok=True)
    stem = "map" if map_image else "merge"
    path = folder / f"{stem}-{uuid4().hex[:12]}.{suffix}"
    path.write_bytes(body)
    return {"token": cosmetics.register(path), "name": path.name}


def share_merge(action, data):
    text = data.get("text", "")
    if not isinstance(text, str) or len(text) > 280:
        raise ValueError("Caption is too long.")
    if action == "compose":
        if not webbrowser.open("https://twitter.com/intent/tweet?" + urlencode({"text": text})):
            raise ValueError("Could not open the X draft in your browser.")
        return {"ok": True}
    if action != "post" or not cosmetics.twitter.ready:
        raise ValueError("Direct posting to X is unavailable.")
    try:
        body = b64decode(data["image"], validate=True)
        if not 0 < len(body) <= 5_000_000:
            raise ValueError("The X image exceeds 5 MB.")
        with Image.open(io.BytesIO(body)) as image:
            if image.format != "JPEG" or max(image.size) > 4096:
                raise ValueError("Unsupported X image or dimensions.")
            image.load()
    except (Base64Error, TypeError, SyntaxError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid X image.") from exc
    with TemporaryDirectory() as folder:
        path = Path(folder) / "fnleak-merge.jpg"
        path.write_bytes(body)
        try:
            cosmetics.twitter.tweet_with_media(str(path), text)
        except RuntimeError as exc:
            raise ValueError("X could not confirm the post. Check X before retrying or open a draft.") from exc
    return {"ok": True}
