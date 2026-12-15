"""Let users fix detected boxes, and keep a record of every fix."""

from datetime import datetime, timezone

from flask import Blueprint, jsonify, request, session

from db import get_db

editor_bp = Blueprint("editor", __name__)

MIN_SIZE = 5
MAX_CHANGES = 100


def clean_box(bbox, image_size=None):
    """Validate [x1, y1, x2, y2]; sort, round and keep it inside the image."""
    if (
        not isinstance(bbox, list)
        or len(bbox) != 4
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) for v in bbox
        )
    ):
        raise ValueError("bbox must be four numbers")
    x1, x2 = sorted(int(round(v)) for v in (bbox[0], bbox[2]))
    y1, y2 = sorted(int(round(v)) for v in (bbox[1], bbox[3]))
    x1, y1 = max(x1, 0), max(y1, 0)
    if image_size:
        x2, y2 = min(x2, image_size[0]), min(y2, image_size[1])
    if x2 - x1 < MIN_SIZE or y2 - y1 < MIN_SIZE:
        raise ValueError("box is too small")
    return [x1, y1, x2, y2]


def find_item(db, item_id, user_id):
    """Return (photo document, item) for one of the user's items, or raise."""
    if not isinstance(item_id, str) or not item_id:
        raise ValueError("invalid item id")
    photo = db.predictions.find_one({"user_id": user_id, "items.id": item_id})
    items = photo.get("items", []) if photo else []
    for item in items:
        if item.get("id") == item_id and not item.get("deleted"):
            return photo, item
    raise LookupError("item not found")


def plan_change(db, user_id, change):
    """Check one change completely before anything is written."""
    if not isinstance(change, dict):
        raise ValueError("each change must be an object")
    action = change.get("action")
    if action not in ("update", "delete"):
        raise ValueError("action must be update or delete")
    photo, item = find_item(db, change.get("id"), user_id)
    after = None
    if action == "update":
        after = {"bbox": clean_box(change.get("bbox"), photo.get("image_size"))}
    return {"action": action, "photo": photo, "item": item, "after": after}


def apply_change(db, user_id, plan, now):
    """Write one checked change inside its photo document, and record it."""
    photo, item = plan["photo"], plan["item"]
    if plan["action"] == "delete":
        update = {"deleted": True}
    else:
        update = {**plan["after"], "edited": True}
    update["updated_at"] = now
    db.predictions.update_one(
        {"_id": photo["_id"], "items.id": item["id"]},
        {"$set": {f"items.$.{key}": value for key, value in update.items()}},
    )
    db.corrections.insert_one(
        {
            "photo_id": photo["_id"],
            "item_id": item["id"],
            "room_id": photo.get("room_id"),
            "user_id": user_id,
            "action": plan["action"],
            "before": {"label": item.get("label"), "bbox": item.get("bbox")},
            "after": plan["after"],
            "model_confidence": item.get("confidence"),
            "created_at": now,
        }
    )
    return item["id"]


@editor_bp.post("/api/corrections")
def save_corrections():
    """Apply a batch of the user's box edits. All are checked before any is saved."""
    if "user_id" not in session:
        return jsonify(error="Please log in."), 401
    changes = (request.get_json(silent=True) or {}).get("changes")
    if not isinstance(changes, list) or not changes or len(changes) > MAX_CHANGES:
        return jsonify(error=f"Send 1-{MAX_CHANGES} changes."), 400

    db = get_db()
    user_id = session["user_id"]
    try:
        plans = [plan_change(db, user_id, change) for change in changes]
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except LookupError as exc:
        return jsonify(error=str(exc)), 404

    now = datetime.now(timezone.utc)
    ids = [apply_change(db, user_id, plan, now) for plan in plans]
    return jsonify(saved=len(ids), ids=ids)
