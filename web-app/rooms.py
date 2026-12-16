"""Room photos: store each uploaded photo in MongoDB and serve it to logged in users.

Photos are kept in GridFS, because a full-size photo can be several MB. Each photo's
GridFS `_id` is its room id, which is also saved on the photo's prediction,
so every detected item links back to the photo it came from.
"""

from datetime import datetime, timezone

import gridfs
from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, abort, send_file, session

from db import get_db

rooms_bp = Blueprint("rooms", __name__)

PHOTO_BUCKET = "room_photos"
CONTENT_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def photo_store():
    """The GridFS bucket that holds room photos."""
    return gridfs.GridFS(get_db(), collection=PHOTO_BUCKET)


def new_room_id():
    """A fresh id for an uploaded room photo."""
    return str(ObjectId())


def save_room_photo(room_id, user_id, data, filename, extension):
    """Store an uploaded room photo under its room id."""
    photo_store().put(
        data,
        _id=ObjectId(room_id),
        filename=filename,
        metadata={
            "user_id": user_id,
            "content_type": CONTENT_TYPES.get(extension, "application/octet-stream"),
            "uploaded_at": datetime.now(timezone.utc),
        },
    )


def find_room_photo(room_id):
    """The stored photo for this room, or None."""
    try:
        oid = ObjectId(room_id)
    except (InvalidId, TypeError):
        return None
    return photo_store().find_one({"_id": oid})


@rooms_bp.get("/rooms/<room_id>/photo")
def room_photo(room_id):
    """Send a room photo to any logged in user."""
    if "user_id" not in session:
        abort(401)
    photo = find_room_photo(room_id)
    if photo is None:
        abort(404)
    response = send_file(
        photo,
        mimetype=photo.metadata.get("content_type", "application/octet-stream"),
        download_name=photo.filename,
        max_age=3600,
    )
    # "private": only the user's own browser may cache it, not shared caches;
    # "nosniff": browsers must treat the file as the image type we say it is
    response.headers["Cache-Control"] = "private, max-age=3600"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
