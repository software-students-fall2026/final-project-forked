"""Let users correct detected items, and keep a record of every correction."""

import os
from datetime import datetime, timezone
from functools import lru_cache

import requests
from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, jsonify, request, session

from db import get_db

editor_bp = Blueprint("editor", __name__)

ML_CLIENT_URL = os.getenv("ML_CLIENT_URL", "http://localhost:6700")
MAX_LABEL = 40
MIN_SIZE = 5
MAX_CHANGES = 100


@lru_cache(maxsize=1)
def get_category_names():
    """Ask the ML client which categories exist (cached after the first call)."""
    response = requests.get(f"{ML_CLIENT_URL}/categories", timeout=5)
    response.raise_for_status()
    return tuple(response.json()["categories"])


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
    label = (label or "").strip() if isinstance(label, str) else ""
    if not label or len(label) > MAX_LABEL:
        raise ValueError(f"label must be 1-{MAX_LABEL} characters")
    if category not in get_category_names():
        raise ValueError("unknown category")
    return label, category


def own_item(db, item_id, user_id):
    """Return the user's item, or raise if it isn't theirs or doesn't exist."""
    try:
        oid = ObjectId(item_id)
    except (InvalidId, TypeError) as exc:
        raise ValueError("invalid item id") from exc
    item = db.items.find_one({"_id": oid, "user_id": user_id, "deleted": {"$ne": True}})
    if item is None:
        raise LookupError("item not found")
    return item


def plan_change(db, user_id, change):
    """Check one change completely before anything is written."""
    if not isinstance(change, dict):
        raise ValueError("each change must be an object")
    action = change.get("action")
    if action == "add":
        label, category = clean_label(change.get("label"), change.get("category"))
        bbox = clean_box(change.get("bbox"))
        after = {"label": label, "category": category, "bbox": bbox}
        return {"action": "add", "item": None, "before": None, "after": after}
    if action not in ("update", "delete"):
        raise ValueError("action must be add, update or delete")

    item = own_item(db, change.get("id"), user_id)
    before = {k: item.get(k) for k in ("label", "category", "bbox")}
    if action == "delete":
        return {"action": "delete", "item": item, "before": before, "after": None}
    label, category = clean_label(
        change.get("label", item["label"]), change.get("category", item["category"])
    )
    bbox = clean_box(change.get("bbox", item["bbox"]), item.get("image_size"))
    after = {"label": label, "category": category, "bbox": bbox}
    return {"action": "update", "item": item, "before": before, "after": after}


def apply_change(db, user_id, plan, now):
    """Write one checked change, and record it. Returns the item's id."""
    item = plan["item"]
    if plan["action"] == "add":
        result = db.items.insert_one(
            {**plan["after"], "source": "user", "user_id": user_id, "created_at": now}
        )
        item_id, room_id, confidence = result.inserted_id, None, None
    else:
        item_id, room_id = item["_id"], item.get("room_id")
        confidence = item.get("confidence")
        update = (
            {"deleted": True}
            if plan["action"] == "delete"
            else {**plan["after"], "edited": True}
        )
        db.items.update_one({"_id": item_id}, {"$set": {**update, "updated_at": now}})

    db.corrections.insert_one(
        {
            "item_id": item_id,
            "room_id": room_id,
            "user_id": user_id,
            "action": plan["action"],
            "before": plan["before"],
            "after": plan["after"],
            "model_confidence": confidence,
            "created_at": now,
        }
    )
    return str(item_id)


@editor_bp.get("/api/categories")
def list_categories():
    """Categories for the editor's dropdown."""
    try:
        return jsonify(categories=list(get_category_names()))
    except requests.RequestException:
        return jsonify(error="Categories are unavailable."), 502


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
    except requests.RequestException:
        return jsonify(error="Categories are unavailable."), 502

    now = datetime.now(timezone.utc)
    ids = [apply_change(db, user_id, plan, now) for plan in plans]
    return jsonify(saved=len(ids), ids=ids)
