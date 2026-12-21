"""Bound multipart reads and inspect the unmodified source bytes."""

import hashlib
from dataclasses import dataclass
from io import BytesIO
from threading import Lock
from unicodedata import category

from fastapi import HTTPException, Request, UploadFile
from fastapi.routing import APIRoute
from PIL import Image

MAX_BYTES = 10 * 1024 * 1024
# Upload verification and extraction share the same process memory budget.
decode_slot = Lock()
MAX_REQUEST = MAX_BYTES + 65536
FORMATS = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}


class ArtworkRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def limited(request: Request):
            if request.method != "POST":
                return await handler(request)
            length = request.headers.get("content-length")
            if length and (
                not length.isdecimal() or len(length) > 12 or int(length) > MAX_REQUEST
            ):
                raise HTTPException(413, "Upload exceeds 10 MiB")
            received = 0

            async def receive():
                nonlocal received
                message = await request.receive()
                received += len(message.get("body", b""))
                if received > MAX_REQUEST:
                    raise HTTPException(413, "Upload exceeds 10 MiB")
                return message

            return await handler(Request(request.scope, receive))

        return limited


@dataclass(frozen=True)
class Source:
    name: str
    mime: str
    width: int
    height: int
    sha256: str
    data: bytes


def inspect_image(file: UploadFile) -> Source:
    name = file.filename or ""
    stem, _, extension = name.rpartition(".")
    if (
        not stem.strip(". ")
        or len(name) > 255
        or name != name.strip()
        or ".." in name
        or any(c in '/\\:*?"<>|' or category(c).startswith("C") for c in name)
    ):
        raise HTTPException(422, "Unsafe or missing filename")
    mime = FORMATS.get(extension.lower())
    if not mime or file.content_type != mime:
        raise HTTPException(415, "Choose a PNG or JPEG with matching file type")
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Upload exceeds 10 MiB")
    try:
        with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as image:
            if Image.MIME[image.format] != mime:
                raise HTTPException(415, "Image format does not match file type")
            width, height = image.size
            if max(width, height) > 10000 or width * height > 25_000_000:
                raise HTTPException(422, "Limit images to 10,000 px per side and 25 MP")
            if getattr(image, "n_frames", 1) != 1:
                raise HTTPException(415, "Animated images are unsupported")
            if not data.endswith(
                b"IEND\xaeB\x60\x82" if mime == "image/png" else b"\xff\xd9"
            ):
                raise ValueError
            image.verify()
        with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as image:
            image.load()
    except (
        Image.DecompressionBombError,
        OSError,
        ValueError,
        SyntaxError,
        OverflowError,
        EOFError,
    ):
        raise HTTPException(422, "Unreadable or damaged image") from None
    return Source(name, mime, width, height, hashlib.sha256(data).hexdigest(), data)
