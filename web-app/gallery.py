"""Gallery routes: show the items detected in a user's room photos."""

from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
    abort,
)

from db import get_db

gallery_bp = Blueprint("gallery", __name__)

MAX_DELETE = 200


def room_summary(prediction):
    """What the room list needs about one upload."""
    items = [i for i in prediction.get("items", []) if not i.get("deleted")]
    return {
        "id": str(prediction["_id"]),
        "room_id": prediction.get("room_id"),  # for the photo; None on old uploads
        "created_at": prediction.get("created_at"),
        "items": items,
    }


def get_user_rooms(user_id):
    """The user's rooms that still have stickers, newest first."""
    predictions = get_db().predictions.find({"user_id": user_id}).sort("created_at", -1)
    return [r for r in map(room_summary, predictions) if r["items"]]


def get_user_room(user_id, prediction_id):
    """One of the user's rooms, or None if it isn't theirs or doesn't exist."""
    try:
        oid = ObjectId(prediction_id)
    except (InvalidId, TypeError):
        return None
    prediction = get_db().predictions.find_one({"_id": oid, "user_id": user_id})
    return room_summary(prediction) if prediction else None


@gallery_bp.route("/gallery")
def gallery():
    """List the logged-in user's rooms."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    return render_template("gallery.html", rooms=get_user_rooms(session["user_id"]))


@gallery_bp.route("/gallery/rooms/<room_key>")
def room(room_key):
    """Show one of the user's rooms and its stickers."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    found = get_user_room(session["user_id"], room_key)
    if found is None:
        abort(404)
    return render_template("room.html", room=found)


@gallery_bp.route("/gallery/rooms/<room_key>/decorate")
def decorate(room_key):
    """Editor for placing stickers onto one room's photo."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    found = get_user_room(session["user_id"], room_key)
    if found is None or not found["room_id"]:
        abort(404)
    return render_template("decorate.html", room=found)


def delete_user_items(user_id, item_ids):
    """Mark the user's items with these ids as deleted. Returns how many were.

    Items stay in their prediction with `deleted: True`, the same way the
    editor deletes, so the gallery hides them but the record is kept.
    """
    db = get_db()
    now = datetime.now(timezone.utc)
    deleted = 0
    for item_id in set(item_ids):
        result = db.predictions.update_one(
            {
                "user_id": user_id,
                "items": {"$elemMatch": {"id": item_id, "deleted": {"$ne": True}}},
            },
            {"$set": {"items.$.deleted": True, "items.$.deleted_at": now}},
        )
        deleted += result.modified_count
    return deleted


@gallery_bp.post("/gallery/delete")
def delete_items():
    """Delete the stickers the user selected, then go back to their room."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    # Only send the user back to a room that is theirs; otherwise the room list.
    room_key = request.form.get("room_key")
    if room_key and get_user_room(session["user_id"], room_key):
        back = url_for("gallery.room", room_key=room_key)
    else:
        back = url_for("gallery.gallery")

    item_ids = [i for i in request.form.getlist("item_ids") if i][:MAX_DELETE]
    if not item_ids:
        flash("Select at least one sticker to delete.")
        return redirect(back)

    deleted = delete_user_items(session["user_id"], item_ids)
    flash(f"Deleted {deleted} sticker{'s' if deleted != 1 else ''}.")
    return redirect(back)
