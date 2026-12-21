"""Preserve sparse text across panels without assuming a fixed dieline."""

from contextlib import closing
from io import BytesIO
from math import sqrt
from pathlib import Path
from shutil import which

import cv2
import numpy as np
import pytesseract
from PIL import Image
from pydantic import BaseModel, Field

from app.images import decode_slot
from app.settings import ExtractionSettings

# One extraction slot shares a fractional CPU with the HTTP server.
cv2.setNumThreads(1)


class Box(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)


class Word(BaseModel):
    text: str
    box: Box
    confidence: float | None = Field(ge=0, le=100)


class Line(Word):
    words: list[Word]


class OCR(BaseModel):
    width: int
    height: int
    engine: str
    preprocessing: str
    raw_text: str
    lines: list[Line]


def bounds(words: list[Word]) -> Box:
    x = min(w.box.x for w in words)
    y = min(w.box.y for w in words)
    return Box(
        x=x,
        y=y,
        w=max(w.box.x + w.box.w for w in words) - x,
        h=max(w.box.y + w.box.h for w in words) - y,
    )


def confidence(words: list[Word]) -> float | None:
    values = [w.confidence for w in words if w.confidence is not None]
    return round(sum(values) / len(values), 2) if values else None


def read_tsv(tsv: str, width: int, height: int) -> list[Line]:
    groups: dict[tuple[str, ...], list[Word]] = {}
    for row in tsv.splitlines()[1:]:
        parts = row.split("\t", 11)
        if len(parts) != 12 or parts[0] != "5" or not parts[-1].strip():
            continue
        x, y, w, h = map(int, parts[6:10])
        if w <= 0 or h <= 0 or min(x, y) < 0 or x + w > width or y + h > height:
            continue
        score = float(parts[10])
        groups.setdefault(tuple(parts[1:5]), []).append(
            Word(
                text=parts[11],
                confidence=score if 0 <= score <= 100 else None,
                box=Box(x=x / width, y=y / height, w=w / width, h=h / height),
            )
        )
    return [
        Line(
            text=" ".join(w.text for w in words),
            words=words,
            box=bounds(words),
            confidence=confidence(words),
        )
        for words in groups.values()
    ]


def grayscale(image: Image.Image) -> np.ndarray:
    if "A" not in image.getbands() and "transparency" not in image.info:
        return np.asarray(image.convert("L"))
    # Preserve Pillow's exact white composite and luminance rounding without
    # retaining two additional full-size colour images for transparent packs.
    gray = np.empty((image.height, image.width), dtype=np.uint8)
    for y in range(0, image.height, 128):
        end = min(y + 128, image.height)
        with image.crop((0, y, image.width, end)) as strip:
            with (
                strip.convert("RGBA") as rgba,
                Image.new("RGB", strip.size, "white") as white,
            ):
                white.paste(rgba, mask=rgba.getchannel("A"))
                gray[y:end] = np.asarray(white.convert("L"))
    return gray


def prepare(image: Image.Image) -> np.ndarray:
    gray = grayscale(image)
    factor = min(2.5, sqrt(8_000_000 / (image.width * image.height)))
    return cv2.resize(
        gray,
        (max(1, round(image.width * factor)), max(1, round(image.height * factor))),
        interpolation=cv2.INTER_CUBIC if factor > 1 else cv2.INTER_AREA,
    )


def recognize(data: bytes, config: ExtractionSettings) -> OCR:
    executable = config.tesseract_cmd or which("tesseract")
    fallback = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    pytesseract.pytesseract.tesseract_cmd = executable or (
        str(fallback) if fallback.exists() else "tesseract"
    )
    with (
        decode_slot,
        closing(Image.open(BytesIO(data), formats=("PNG", "JPEG"))) as image,
    ):
        width, height = image.size
        pixels = prepare(image)
    ph, pw = pixels.shape
    tsv = pytesseract.image_to_data(pixels, lang="eng", config="--psm 11", timeout=45)
    lines = read_tsv(tsv, pw, ph)
    if sum(len(line.words) for line in lines) > 4000:
        raise ValueError("OCR response too large")
    return OCR(
        width=width,
        height=height,
        engine=str(pytesseract.get_tesseract_version()),
        preprocessing=f"grayscale {pw}x{ph}, full frame, eng psm 11",
        raw_text="\n".join(line.text for line in lines),
        lines=lines,
    )
