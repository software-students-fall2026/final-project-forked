"""Sticker routes for the decorate editor: rooms, their stickers, and sticker images.

The editor's sticker tray loads data in small pieces instead of embedding
every sticker in the page:

    GET /api/stickers               all users' stickers sorted by object type
    GET /api/rooms                  all users' rooms (no images), for the room picker
    GET /api/rooms/<key>/stickers   one room's stickers, with an image URL each
    GET /stickers/<id>.png          one sticker's PNG, cached by the browser

so sticker images are only fetched when shown.
"""

import base64
import binascii
from io import BytesIO

from flask import Blueprint, abort, jsonify, send_file, session, url_for

from db import get_db
from gallery import get_public_room

stickers_bp = Blueprint("stickers", __name__)


def visible(item):
    """Whether an item can be used as a sticker: has an id and image, not deleted."""
    return bool(item.get("id")) and bool(item.get("image")) and not item.get("deleted")


def sticker_json(item):
    """Turn one stored item into the JSON the sticker tray expects."""
    data = {
        "id": item["id"],
        "label": item.get("label", ""),
        "category": item.get("category", ""),
        "image": url_for("stickers.sticker_image", item_id=item["id"]),
    }
    if "bbox" in item:
        data["bbox"] = item["bbox"]
    return data


def find_sticker(item_id):
    """Any non-deleted item with this id across users, or None."""
    match = {"$elemMatch": {"id": item_id, "deleted": {"$ne": True}}}
    prediction = get_db().predictions.find_one(
        {"items": match},
        {"items": match},  # return only the matching item, not the whole room
    )
    return prediction["items"][0] if prediction else None


@stickers_bp.get("/api/stickers")
def all_stickers():
    """All users' visible stickers, sorted by object type (category) then label."""
    if "user_id" not in session:
        return jsonify(error="Please log in."), 401

    db = get_db()
    usernames = {
        str(user["_id"]): user["username"]
        for user in db.users.find({}, {"username": 1})
    }

    predictions = db.predictions.find({}, {"user_id": 1, "items": 1})
    stickers = []
    for prediction in predictions:
        owner_id = prediction.get("user_id")
        is_mine = owner_id == session["user_id"]
        owner_name = "My Room" if is_mine else f"@{usernames.get(owner_id, 'user')}"

        for item in prediction.get("items", []):
            if not visible(item):
                continue
            data = sticker_json(item)
            data["owner_name"] = owner_name
            data["is_mine"] = is_mine
            stickers.append(data)

    stickers.sort(
        key=lambda s: (
            (s.get("category") or "Other").lower(),
            (s.get("label") or "").lower(),
        )
    )
    return jsonify(stickers=stickers)


@stickers_bp.get("/api/rooms")
def list_rooms():
    """All users' rooms that still have stickers, newest first, without images."""
    if "user_id" not in session:
        return jsonify(error="Please log in."), 401

    db = get_db()
    usernames = {
        str(user["_id"]): user["username"]
        for user in db.users.find({}, {"username": 1})
    }

    predictions = db.predictions.find(
        {},
        {"items.image": 0},  # images are big and not needed for the list
    ).sort("created_at", -1)

    rooms = []
    for prediction in predictions:
        count = sum(
            1
            for item in prediction.get("items", [])
            if item.get("id") and not item.get("deleted")
        )
        if not count:
            continue
        room_id = prediction.get("room_id")
        created_at = prediction.get("created_at")
        owner_id = prediction.get("user_id")
        is_mine = owner_id == session["user_id"]
        owner_name = "My Room" if is_mine else f"@{usernames.get(owner_id, 'user')}"

        rooms.append(
            {
                "key": str(prediction["_id"]),
                "owner_name": owner_name,
                "is_mine": is_mine,
                "photo": (
                    url_for("rooms.room_photo", room_id=room_id) if room_id else None
                ),
                "created_at": created_at.isoformat() if created_at else None,
                "count": count,
            }
        )

    rooms.sort(key=lambda r: (not r["is_mine"],))
    return jsonify(rooms=rooms)


@stickers_bp.get("/api/rooms/<room_key>/stickers")
def room_stickers(room_key):
    """Any room's stickers, sorted by object type (category)."""
    if "user_id" not in session:
        return jsonify(error="Please log in."), 401

    room = get_public_room(room_key)
    if room is None:
        return jsonify(error="Room not found."), 404
    stickers = [sticker_json(item) for item in room["items"] if visible(item)]
    stickers.sort(
        key=lambda s: (
            (s.get("category") or "Other").lower(),
            (s.get("label") or "").lower(),
        )
    )
    return jsonify(stickers=stickers)


@stickers_bp.get("/stickers/<item_id>.png")
def sticker_image(item_id):
    """Send one sticker's PNG to any logged-in user."""
    if "user_id" not in session:
        abort(401)

    item = find_sticker(item_id)
    if item is None or not item.get("image"):
        abort(404)
    try:
        png = base64.b64decode(item["image"], validate=True)
    except (binascii.Error, ValueError):
        abort(404)

    response = send_file(BytesIO(png), mimetype="image/png", max_age=86400)
    # a sticker's image never changes, so the browser can reuse it for a day;
    # "private" keeps shared caches from storing one user's stickers
    response.headers["Cache-Control"] = "private, max-age=86400"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
