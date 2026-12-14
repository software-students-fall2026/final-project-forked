"""Group detector labels into the app's sticker categories."""

CATEGORIES = {
    "chair": "seating",
    "couch": "seating",
    "bench": "seating",
    "bed": "bed",
    "dining table": "table",
    "tv": "electronics",
    "laptop": "desk item",
    "keyboard": "desk item",
    "mouse": "desk item",
    "cell phone": "desk item",
    "book": "desk item",
    "clock": "decor",
    "vase": "decor",
    "potted plant": "decor",
    "teddy bear": "decor",
    "refrigerator": "appliance",
    "microwave": "appliance",
    "oven": "appliance",
    "sink": "fixture",
    "toilet": "fixture",
}
DEFAULT_CATEGORY = "other"
IGNORED = {"person", "cat", "dog"}  # not furniture: don't make stickers of these


def categorize(label):
    """Return the app category for a detector label."""
    return CATEGORIES.get(label, DEFAULT_CATEGORY)


def is_furniture(label):
    """Check if the object is supported by the app."""
    return label in CATEGORIES
