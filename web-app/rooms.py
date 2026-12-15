"""Store each uploaded photo in MongoDB and serve it to logged in users."""

import base64
from io import BytesIO

from bson import ObjectId
from flask import Blueprint, abort, send_file, session

from db import get_db

rooms_bp = Blueprint("rooms", __name__)

CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def new_room_id():
    """New id for an uploaded room photo."""
    return str(ObjectId())


def save_room_photo(room_id, user_id, data, filename, extension):
    """Save an uploaded room photo."""
    photo = {
        "image": base64.b64encode(data).decode("ascii"),
        "filename": filename,
        "content_type": CONTENT_TYPES.get(extension, "application/octet-stream"),
    }
    get_db().predictions.update_one(
        {"room_id": room_id, "user_id": user_id},
        {"$set": {"photo": photo}},
    )


def find_room_photo(room_id):
    """The stored photo for this room."""
    prediction = get_db().predictions.find_one({"room_id": room_id}, {"photo": 1})
    if prediction is None:
        return None
    return prediction.get("photo")


@rooms_bp.get("/rooms/<room_id>/photo")
def room_photo(room_id):
    """Send a room photo to any logged in user."""
    if "user_id" not in session:
        abort(401)
    photo = find_room_photo(room_id)
    if photo is None:
        abort(404)
    response = send_file(
        BytesIO(base64.b64decode(photo["image"])),
        mimetype=photo["content_type"],
        download_name=photo["filename"],
        max_age=3600,
    )
    return response
