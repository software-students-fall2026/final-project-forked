"""Group detector labels into the app's sticker categories."""

CATEGORIES = {
    "chair": "seating",
    "couch": "seating",
    "bench": "seating",
    "bed": "bed",
    "dining table": "table",
    "tv": "electronics",
    "remote": "electronics",
    "laptop": "desk item",
    "keyboard": "desk item",
    "mouse": "desk item",
    "cell phone": "desk item",
    "book": "desk item",
    "scissors": "desk item",
    "clock": "decor",
    "vase": "decor",
    "potted plant": "decor",
    "teddy bear": "decor",
    "refrigerator": "appliance",
    "microwave": "appliance",
    "oven": "appliance",
    "toaster": "appliance",
    "sink": "fixture",
    "toilet": "fixture",
    "bottle": "kitchenware",
    "wine glass": "kitchenware",
    "cup": "kitchenware",
    "bowl": "kitchenware",
    "fork": "kitchenware",
    "knife": "kitchenware",
    "spoon": "kitchenware",
    "hair drier": "bathroom",
    "toothbrush": "bathroom",
    "backpack": "bags & accessories",
    "handbag": "bags & accessories",
    "suitcase": "bags & accessories",
    "umbrella": "bags & accessories",
    "tie": "bags & accessories",
    "sports ball": "sports & hobby",
    "baseball bat": "sports & hobby",
    "baseball glove": "sports & hobby",
    "tennis racket": "sports & hobby",
    "skateboard": "sports & hobby",
    "surfboard": "sports & hobby",
    "skis": "sports & hobby",
    "snowboard": "sports & hobby",
    "frisbee": "sports & hobby",
    "kite": "sports & hobby",
    "bicycle": "sports & hobby",
}
DEFAULT_CATEGORY = "other"
IGNORED = {"person", "cat", "dog"}  # not furniture: don't make stickers of these


def categorize(label):
    """Return the app category for a detector label."""
    return CATEGORIES.get(label, DEFAULT_CATEGORY)


def is_furniture(label):
    """Check if the object is supported by the app."""
    return label in CATEGORIES
