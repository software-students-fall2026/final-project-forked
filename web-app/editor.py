"""Let users fix detected boxes, and keep a record of every fix."""

from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, jsonify, request, session

from db import get_db

editor_bp = Blueprint("editor", __name__)
MIN_SIZE = 5


def clean_box(bbox, image_size):
    """Check a [x1, y1, x2, y2] box, sort its corners and keep it inside the image."""
    if not isinstance(bbox, list) or len(bbox) != 4:
        raise ValueError("bbox must be four numbers")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in bbox):
        raise ValueError("bbox must be four numbers")
    x1, x2 = sorted((round(bbox[0]), round(bbox[2])))
    y1, y2 = sorted((round(bbox[1]), round(bbox[3])))
    width, height = image_size
    box = [max(x1, 0), max(y1, 0), min(x2, width), min(y2, height)]
    if box[2] - box[0] < MIN_SIZE or box[3] - box[1] < MIN_SIZE:
        raise ValueError("box is too small")
    return box


def find_own_item(item_id):
    """Return the logged-in user's item, or None."""
    try:
        oid = ObjectId(item_id)
    except InvalidId:
        return None
    return get_db().items.find_one(
        {"_id": oid, "user_id": session["user_id"], "deleted": {"$ne": True}}
    )


def record(item, action, after):
    """Save one correction, for training the model later."""
    get_db().corrections.insert_one(
        {
            "item_id": item["_id"],
            "user_id": session["user_id"],
            "action": action,
            "before": {"label": item["label"], "bbox": item["bbox"]},
            "after": after,
            "model_confidence": item.get("confidence"),
            "created_at": datetime.now(timezone.utc),
        }
    )


@editor_bp.post("/api/items/<item_id>/box")
def update_box(item_id):
    """Move or resize one of the user's boxes."""
    if "user_id" not in session:
        return jsonify(error="Please log in."), 401
    item = find_own_item(item_id)
    if item is None:
        return jsonify(error="Item not found."), 404
    try:
        bbox = clean_box(
            (request.get_json(silent=True) or {}).get("bbox"), item["image_size"]
        )
    except ValueError as exc:
        return jsonify(error=str(exc)), 400

    get_db().items.update_one(
        {"_id": item["_id"]}, {"$set": {"bbox": bbox, "edited": True}}
    )
    record(item, "update", {"label": item["label"], "bbox": bbox})
    return jsonify(id=item_id, bbox=bbox)


@editor_bp.post("/api/items/<item_id>/delete")
def delete_item(item_id):
    """Hide a wrong detection (kept in the database for training)."""
    if "user_id" not in session:
        return jsonify(error="Please log in."), 401
    item = find_own_item(item_id)
    if item is None:
        return jsonify(error="Item not found."), 404

    get_db().items.update_one({"_id": item["_id"]}, {"$set": {"deleted": True}})
    record(item, "delete", None)
    return jsonify(id=item_id, deleted=True)