"""COCO category labels (YOLOX output order) and search aliases.

The order below is the standard COCO 80-class order used by the released
YOLOX ONNX weights: output class index ``i`` corresponds to
``COCO_CATEGORIES[i]``. Do not reorder.
"""

from __future__ import annotations

COCO_CATEGORIES: list[str] = [
    "person",
    "bicycle",
    "car",
    "motorcycle",
    "airplane",
    "bus",
    "train",
    "truck",
    "boat",
    "traffic light",
    "fire hydrant",
    "stop sign",
    "parking meter",
    "bench",
    "bird",
    "cat",
    "dog",
    "horse",
    "sheep",
    "cow",
    "elephant",
    "bear",
    "zebra",
    "giraffe",
    "backpack",
    "umbrella",
    "handbag",
    "tie",
    "suitcase",
    "frisbee",
    "skis",
    "snowboard",
    "sports ball",
    "kite",
    "baseball bat",
    "baseball glove",
    "skateboard",
    "surfboard",
    "tennis racket",
    "bottle",
    "wine glass",
    "cup",
    "fork",
    "knife",
    "spoon",
    "bowl",
    "banana",
    "apple",
    "sandwich",
    "orange",
    "broccoli",
    "carrot",
    "hot dog",
    "pizza",
    "donut",
    "cake",
    "chair",
    "couch",
    "potted plant",
    "bed",
    "dining table",
    "toilet",
    "tv",
    "laptop",
    "mouse",
    "remote",
    "keyboard",
    "cell phone",
    "microwave",
    "oven",
    "toaster",
    "sink",
    "refrigerator",
    "book",
    "clock",
    "vase",
    "scissors",
    "teddy bear",
    "hair drier",
    "toothbrush",
]

assert len(COCO_CATEGORIES) == 80
assert len(set(COCO_CATEGORIES)) == 80

# Aliases are deliberately conservative: only unambiguous synonyms or
# spelling variants of a single COCO category. Ambiguous everyday words
# (e.g. "bag", which could be a backpack, handbag, or suitcase, or
# "keys"/"wallet", which COCO does not contain at all) are NOT aliased,
# so search can honestly report them as unsupported instead of guessing.
ALIASES: dict[str, str] = {
    "notebook": "book",
    "mug": "cup",
    "phone": "cell phone",
    "mobile phone": "cell phone",
    "smartphone": "cell phone",
    "television": "tv",
    "sofa": "couch",
    "bike": "bicycle",
    "motorbike": "motorcycle",
    "aeroplane": "airplane",
    "plane": "airplane",
    "hair dryer": "hair drier",
    "fridge": "refrigerator",
    "plant": "potted plant",
    "table": "dining table",
    "computer mouse": "mouse",
    "remote control": "remote",
    "racket": "tennis racket",
    "ball": "sports ball",
    "teddy": "teddy bear",
}

assert all(target in COCO_CATEGORIES for target in ALIASES.values())


def _normalize(query: str) -> str:
    return " ".join(query.strip().lower().replace("-", " ").replace("_", " ").split())


def resolve_category(query: str | None) -> str | None:
    """Resolve a user search term to a COCO category, or ``None``.

    Handles exact labels, the conservative :data:`ALIASES` above, and
    simple English plurals ("books" -> "book", "buses" -> "bus").
    Returns ``None`` for anything unsupported rather than guessing.
    """
    if not query:
        return None
    term = _normalize(query)
    if term in COCO_CATEGORIES:
        return term
    if term in ALIASES:
        return ALIASES[term]
    # Simple plural forms of labels and aliases.
    candidates: list[str] = []
    if term.endswith("ies") and len(term) > 3:
        candidates.append(term[:-3] + "y")
    if term.endswith("es") and len(term) > 2:
        candidates.append(term[:-2])
    if term.endswith("s") and len(term) > 1:
        candidates.append(term[:-1])
    for candidate in candidates:
        if candidate in COCO_CATEGORIES:
            return candidate
        if candidate in ALIASES:
            return ALIASES[candidate]
    return None
