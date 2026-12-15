"""Sticker routes for the decorate editor: rooms, their stickers, and sticker images.

The editor's sticker tray loads data in small pieces instead of embedding
every sticker in the page:

    GET /api/rooms                  the user's rooms (no images), for the room picker
    GET /api/rooms/<key>/stickers   one room's stickers, with an image URL each
    GET /stickers/<id>.png          one sticker's PNG, cached by the browser

so a room's stickers are only fetched when that room is picked, and each
sticker image only when it is shown.
"""

import base64
import binascii
from io import BytesIO

from flask import Blueprint, abort, jsonify, send_file, session, url_for

from db import get_db
from gallery import get_user_room

stickers_bp = Blueprint("stickers", __name__)


def visible(item):
    """Whether an item can be used as a sticker: has an id and image, not deleted."""
    return bool(item.get("id")) and bool(item.get("image")) and not item.get("deleted")


def sticker_json(item):
    """What the tray needs about one sticker."""
    return {
        "id": item["id"],
        "label": item.get("label"),
        "category": item.get("category"),
        "image": url_for("stickers.sticker_image", item_id=item["id"]),
    }


def find_sticker(user_id, item_id):
    """The user's non-deleted item with this id, or None."""
    match = {"$elemMatch": {"id": item_id, "deleted": {"$ne": True}}}
    prediction = get_db().predictions.find_one(
        {"user_id": user_id, "items": match},
        {"items": match},  # return only the matching item, not the whole room
    )
    return prediction["items"][0] if prediction else None


@stickers_bp.get("/api/rooms")
def list_rooms():
    """The user's rooms that still have stickers, newest first, without images."""
    if "user_id" not in session:
        return jsonify(error="Please log in."), 401

    predictions = (
        get_db()
        .predictions.find(
            {"user_id": session["user_id"]},
            {"items.image": 0},  # images are big and not needed for the list
        )
        .sort("created_at", -1)
    )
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
        rooms.append(
            {
                "key": str(prediction["_id"]),
                "photo": (
                    url_for("rooms.room_photo", room_id=room_id) if room_id else None
                ),
                "created_at": created_at.isoformat() if created_at else None,
                "count": count,
            }
        )
    return jsonify(rooms=rooms)


@stickers_bp.get("/api/rooms/<room_key>/stickers")
def room_stickers(room_key):
    """One of the user's rooms' stickers, each with a URL for its image."""
    if "user_id" not in session:
        return jsonify(error="Please log in."), 401

    room = get_user_room(session["user_id"], room_key)
    if room is None:
        return jsonify(error="Room not found."), 404
    stickers = [sticker_json(item) for item in room["items"] if visible(item)]
    return jsonify(stickers=stickers)


@stickers_bp.get("/stickers/<item_id>.png")
def sticker_image(item_id):
    """Send one sticker's PNG, only to the user it belongs to."""
    if "user_id" not in session:
        abort(401)

    item = find_sticker(session["user_id"], item_id)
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
