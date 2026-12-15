"""Flask API: find objects in room photos and save to database."""

import os
from datetime import datetime, timezone

from flask import Flask, jsonify, request

from categories import CATEGORIES, DEFAULT_CATEGORY, categorize, is_furniture
from db import get_db
from vision import (
    decode_image,
    detect_with_tiles,
    get_detector,
    crop_item,
    to_png_base64,
)

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", os.urandom(24))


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
    results = []
    for bgr in decoded:
        height, width = bgr.shape[:2]
        items = []
        for obj in detect_with_tiles(detector, bgr):
            if not is_furniture(obj["label"]):
                continue
            item = {**obj, "category": categorize(obj["label"])}
            item["image"] = to_png_base64(crop_item(bgr, obj["bbox"]))
            db.items.insert_one(
            result = db.items.insert_one(
                {
                    **item,
                    "detected": {
                        "label": obj["label"],
                        "bbox": obj["bbox"],
                        "confidence": obj["confidence"],
                    },
                    "image_size": [width, height],
                    "source": "model",
                    "user_id": body.get("user_id"),
                    "room_id": body.get("room_id"),
                    "created_at": datetime.now(timezone.utc),
                }
            )
            item["id"] = str(result.inserted_id)
            items.append(item)
        results.append(items)
    return jsonify(results=results)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("ML_CLIENT_PORT", "6700")))
