"""Let users fix, rename, add and delete detected items, and record every fix."""

import base64
import os
from datetime import datetime, timezone
from functools import lru_cache

import requests
from bson import ObjectId
from flask import Blueprint, jsonify, request, session

from db import get_db
from rooms import find_room_photo

editor_bp = Blueprint("editor", __name__)

ML_CLIENT_URL = os.getenv("ML_CLIENT_URL", "http://localhost:6700")
MIN_SIZE = 5
MAX_CHANGES = 100
MAX_LABEL = 40


@lru_cache(maxsize=1)
def get_category_names():
    """Ask the ML client which categories exist (cached after the first call)."""
    response = requests.get(f"{ML_CLIENT_URL}/categories", timeout=5)
    response.raise_for_status()
    return tuple(response.json()["categories"])


def make_sticker(room, bbox):
    """Ask the ML client to cut a sticker from the room photo. None if it can't."""
    photo = find_room_photo(room.get("room_id"))
    if photo is None:
        return None
    encoded = base64.b64encode(photo.read()).decode("ascii")
    try:
        response = requests.post(
            f"{ML_CLIENT_URL}/sticker",
            json={"image": encoded, "bbox": bbox},
            timeout=30,
        )
        response.raise_for_status()
        return response.json().get("image")
    except (requests.RequestException, ValueError):
        return None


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


def clean_label(label, category):
    """Validate a label and category chosen by the user."""
    label = label.strip() if isinstance(label, str) else ""
    if not label or len(label) > MAX_LABEL:
        raise ValueError(f"label must be 1-{MAX_LABEL} characters")
    if category not in get_category_names():
        raise ValueError("unknown category")
    return label, category


def find_room(db, room_id, user_id):
    """Return the user's room (its prediction document), or raise."""
    if not isinstance(room_id, str) or not room_id:
        raise ValueError("invalid room id")
    room = db.predictions.find_one({"room_id": room_id, "user_id": user_id})
    if room is None:
        raise LookupError("room not found")
    return room


def find_item(db, item_id, user_id):
    """Return (room document, item) for one of the user's items, or raise."""
    if not isinstance(item_id, str) or not item_id:
        raise ValueError("invalid item id")
    room = db.predictions.find_one({"user_id": user_id, "items.id": item_id})
    items = room.get("items", []) if room else []
    for item in items:
        if item.get("id") == item_id and not item.get("deleted"):
            return room, item
    raise LookupError("item not found")


def plan_change(db, user_id, change):
    """Check one change completely before anything is written."""
    if not isinstance(change, dict):
        raise ValueError("each change must be an object")
    action = change.get("action")
    if action == "add":
        room, item = find_room(db, change.get("room_id"), user_id), None
        label, category = change.get("label"), change.get("category")
        bbox = change.get("bbox")
    elif action in ("update", "delete"):
        room, item = find_item(db, change.get("id"), user_id)
        if action == "delete":
            return {"action": action, "room": room, "item": item, "after": None}
        label = change.get("label", item.get("label"))
        category = change.get("category", item.get("category"))
        bbox = change.get("bbox", item.get("bbox"))
    else:
        raise ValueError("action must be add, update or delete")
    label, category = clean_label(label, category)
    after = {
        "label": label,
        "category": category,
        "bbox": clean_box(bbox, room.get("image_size")),
    }
    return {"action": action, "room": room, "item": item, "after": after}


def new_item(after, image, now):
    """A user-drawn item, in the same shape as the model's items."""
    return {
        "id": str(ObjectId()),
        **after,
        "confidence": None,
        "image": image,
        "image_stale": image is None,
        "source": "user",
        "detected": None,
        "created_at": now,
    }


def apply_change(db, user_id, plan, now):
    """Write one checked change inside its room document, and record it."""
    room, item, after = plan["room"], plan["item"], plan["after"]
    image = None
    if plan["action"] == "add":
        image = make_sticker(room, after["bbox"])
        added = new_item(after, image, now)
        db.predictions.update_one({"_id": room["_id"]}, {"$push": {"items": added}})
        item_id = added["id"]
    else:
        item_id = item["id"]
        if plan["action"] == "delete":
            update = {"deleted": True}
        else:
            update = {**after, "edited": True}
            if after["bbox"] != item.get("bbox"):
                image = make_sticker(room, after["bbox"])
                update["image_stale"] = image is None
                if image:
                    update["image"] = image
        update["updated_at"] = now
        db.predictions.update_one(
            {"_id": room["_id"], "items.id": item_id},
            {"$set": {f"items.$.{key}": value for key, value in update.items()}},
        )

    before = None
    if item:
        before = {key: item.get(key) for key in ("label", "category", "bbox")}
    db.corrections.insert_one(
        {
            "photo_id": room["_id"],
            "item_id": item_id,
            "room_id": room.get("room_id"),
            "user_id": user_id,
            "action": plan["action"],
            "before": before,
            "after": after,
            "model_confidence": item.get("confidence") if item else None,
            "created_at": now,
        }
    )
    return item_id


@editor_bp.get("/api/categories")
def list_categories():
    """Categories for the editor's dropdown."""
    try:
        return jsonify(categories=list(get_category_names()))
    except requests.RequestException:
        return jsonify(error="Categories are unavailable."), 502


@editor_bp.post("/api/corrections")
def save_corrections():
    """Apply a batch of the user's edits. All are checked before any is saved."""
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
    except requests.RequestException:
        return jsonify(error="Categories are unavailable."), 502

    now = datetime.now(timezone.utc)
    ids = [apply_change(db, user_id, plan, now) for plan in plans]
    return jsonify(saved=len(ids), ids=ids)
