"""Flask API: find objects in room photos and save to database."""

import os
from datetime import datetime, timezone
from bson import ObjectId

from flask import Flask, jsonify, request

from categories import CATEGORIES, DEFAULT_CATEGORY, categorize, is_furniture
from db import get_db
from vision import (
    decode_image,
    detect_with_tiles,
    get_detector,
    get_segmenter,
    crop_edges,
    crop_item,
    make_sticker,
    to_png_base64,
)

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", os.urandom(24))


def sticker_png(segmenter, crop, photo_edges=()):
    """Cut the item out as a transparent PNG; fall back to the plain crop."""
    if crop.size == 0:
        return None
    try:
        sticker = make_sticker(segmenter, crop, photo_edges)
    except (RuntimeError, ValueError):
        app.logger.exception("segmentation failed; saving the plain crop")
        return to_png_base64(crop)
    if not sticker[..., 3].any():  # mask found nothing: keep the whole crop
        return to_png_base64(crop)
    return to_png_base64(sticker)


@app.get("/categories")
def categories():
    """List the categories a user can choose when correcting an item."""
    return jsonify(categories=sorted(set(CATEGORIES.values()) | {DEFAULT_CATEGORY}))


@app.get("/health")
def health():
    """Report that the service is running."""
    return jsonify(status="ok")


@app.post("/predict")
def predict():
    """Detect the items in each room photo, categorize them, and save them."""
    body = request.get_json(silent=True) or {}
    images = body.get("image")

    if not isinstance(images, list) or not images:
        return jsonify(error="send a non-empty list of base64 images"), 400
    try:
        decoded = [decode_image(item) for item in images]
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 400

    db = get_db()
    detector = get_detector()
    segmenter = get_segmenter()
    results = []

    for bgr in decoded:
        height, width = bgr.shape[:2]
        items = []

        for obj in detect_with_tiles(detector, bgr):
            if not is_furniture(obj["label"]):
                continue

            item = {
                **obj,
                "id": str(ObjectId()),
                "category": categorize(obj["label"]),
                "image": sticker_png(
                    segmenter,
                    crop_item(bgr, obj["bbox"]),
                    crop_edges(bgr, obj["bbox"]),
                ),
                "source": "model",
                "detected": {
                    "label": obj["label"],
                    "bbox": obj["bbox"],
                    "confidence": obj["confidence"],
                },
            }
            items.append(item)

        db.predictions.insert_one(
            {
                "user_id": body.get("user_id"),
                "room_id": body.get("room_id"),
                "image_size": [width, height],
                "created_at": datetime.now(timezone.utc),
                "items": items,
            }
        )

        results.append(items)

    return jsonify(results=results)


def clean_bbox(bbox):
    """Check a box sent to /sticker: four numbers. Returns them as ints."""
    if (
        not isinstance(bbox, list)
        or len(bbox) != 4
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in bbox
        )
    ):
        raise ValueError("bbox must be four numbers")
    return [int(round(v)) for v in bbox]


@app.post("/sticker")
def new_sticker():
    """Cut a sticker from a room photo for one box the user drew or moved."""
    body = request.get_json(silent=True) or {}
    encoded = body.get("image")
    try:
        if not isinstance(encoded, str) or not encoded:
            raise ValueError("send the room photo as base64")
        bgr = decode_image(encoded)
        bbox = clean_bbox(body.get("bbox"))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    image = sticker_png(get_segmenter(), crop_item(bgr, bbox), crop_edges(bgr, bbox))
    return jsonify(image=image)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("ML_CLIENT_PORT", "6700")))
