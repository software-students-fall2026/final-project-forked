"""Run the machine-learning client's Flask API: find objects in room photos and save them as stickers"""

import os
from datetime import datetime, timezone

import gridfs
from flask import Flask, jsonify, request

from categories import categorize, is_furniture
from db import get_db
from vision import analyze, decode_image, get_models

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", os.urandom(24))


@app.get("/health")
def health():
    """Report that the service is running."""
    return jsonify(status="ok")


@app.post("/predict")
def predict():
    """Detect and cut out the items in each room photo, and save them."""
    body = request.get_json(silent=True) or {}
    images = body.get("image")
    if not isinstance(images, list) or not images:
        return jsonify(error="send a non-empty list of base64 images"), 400
    try:
        decoded = [decode_image(item) for item in images]
    except (ValueError, TypeError) as exc:
        return jsonify(error=str(exc)), 400

    db = get_db()
    files = gridfs.GridFS(db)
    models = get_models()
    results = []
    for bgr in decoded:
        items = []
        for obj in analyze(models, bgr):
            if not is_furniture(obj["label"]):
                continue
            cutout_id = files.put(
                obj.pop("cutout_png"), content_type="image/png"
            )
            doc = {
                **obj,
                "category": categorize(obj["label"]),
                "cutout_id": cutout_id,
                "user_id": body.get("user_id"),
                "room_id": body.get("room_id"),
                "created_at": datetime.now(timezone.utc),
            }
            db.items.insert_one(doc)
            items.append(
                {
                    "label": doc["label"],
                    "category": doc["category"],
                    "confidence": doc["confidence"],
                    "bbox": doc["bbox"],
                    "cutout_id": str(cutout_id),
                }
            )
        results.append(items)
    return jsonify(results=results)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("ML_CLIENT_PORT", "6700")))