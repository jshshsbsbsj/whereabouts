"""Render an annotated copy of a scene image with detection boxes.

Pure Pillow drawing: no remote fonts or assets. Each category gets a
deterministic colour derived from a hash of its label, with label text
in black or white, whichever contrasts better with that colour.
"""

from __future__ import annotations

import colorsys
import hashlib

from PIL import Image, ImageDraw, ImageFont

from .base import DetectionResult


def color_for_label(label: str) -> tuple[int, int, int]:
    """Deterministic, saturated, readable colour for a category label."""
    digest = hashlib.sha256(label.encode("utf-8")).digest()
    hue = int.from_bytes(digest[:2], "big") / 65535.0
    # Fixed saturation/value keep every colour vivid but not neon, and
    # dark enough that white label text usually wins on contrast.
    r, g, b = colorsys.hsv_to_rgb(hue, 0.72, 0.82)
    return (int(r * 255), int(g * 255), int(b * 255))


def _text_color(bg: tuple[int, int, int]) -> tuple[int, int, int]:
    # Relative luminance approximation; pick the higher-contrast ink.
    luminance = (0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]) / 255.0
    return (0, 0, 0) if luminance > 0.62 else (255, 255, 255)


def _load_font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow without the size argument
        return ImageFont.load_default()


def render_annotated(
    pil_image: Image.Image,
    detections: list[DetectionResult],
) -> Image.Image:
    """Return a new RGB image with boxes + ``label confidence`` tags.

    The input image is not mutated. Boxes use normalized 0..1 coords.
    """
    image = pil_image.convert("RGB").copy()
    width, height = image.size
    if width == 0 or height == 0 or not detections:
        return image

    draw = ImageDraw.Draw(image)
    line_width = max(2, min(width, height) // 200)
    font_size = max(12, min(width, height) // 36)
    font = _load_font(font_size)
    pad = max(3, font_size // 4)

    for det in detections:
        x1 = max(0.0, min(1.0, det.x1)) * width
        y1 = max(0.0, min(1.0, det.y1)) * height
        x2 = max(0.0, min(1.0, det.x2)) * width
        y2 = max(0.0, min(1.0, det.y2)) * height
        if x2 <= x1 or y2 <= y1:
            continue
        color = color_for_label(det.label)
        draw.rectangle([x1, y1, x2, y2], outline=color, width=line_width)

        text = f"{det.label} {det.confidence:.0%}"
        text_bbox = draw.textbbox((0, 0), text, font=font)
        text_w = text_bbox[2] - text_bbox[0]
        text_h = text_bbox[3] - text_bbox[1]
        tag_w = text_w + pad * 2
        tag_h = text_h + pad * 2
        # Tag sits above the box when there is room, else inside the top.
        tag_x = min(max(0.0, x1), max(0.0, width - tag_w))
        tag_y = y1 - tag_h if y1 - tag_h >= 0 else min(y1, max(0.0, height - tag_h))
        draw.rectangle(
            [tag_x, tag_y, tag_x + tag_w, tag_y + tag_h], fill=color
        )
        draw.text(
            (tag_x + pad - text_bbox[0], tag_y + pad - text_bbox[1]),
            text,
            font=font,
            fill=_text_color(color),
        )
    return image
