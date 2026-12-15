"""Gallery routes: show the items detected in a user's room photos."""

from datetime import datetime, timezone

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from db import get_db

gallery_bp = Blueprint("gallery", __name__)

MAX_DELETE = 200


def get_user_items(user_id):
    """Return the items from all of the user's predictions, newest first.

    Each upload is saved as one document in `predictions` with its detected
    items in an `items` array; this flattens them into one list. Items keep
    the upload's `created_at` and `room_id`, and deleted items are skipped.
    """
    predictions = get_db().predictions.find({"user_id": user_id}).sort("created_at", -1)
    items = []
    for prediction in predictions:
        for item in prediction.get("items", []):
            if item.get("deleted"):
                continue
            items.append(
                {
                    **item,
                    "prediction_id": str(prediction["_id"]),
                    "room_id": prediction.get("room_id"),
                    "created_at": prediction.get("created_at"),
                }
            )
    return items


def get_user_rooms(user_id):
    """Return the user's uploads, newest first, each with its stickers."""
    predictions = get_db().predictions.find({"user_id": user_id}).sort("created_at", -1)
    rooms = []

    for prediction in predictions:
        items = [i for i in prediction.get("items", []) if not i.get("deleted")]
        if not items:
            continue
        rooms.append(
            {
                "room_id": prediction.get("room_id"),
                "created_at": prediction.get("created_at"),
                "items": items,
            }
        )

    return rooms


@gallery_bp.route("/gallery")
def gallery():
    """Render the logged-in user's gallery."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    rooms = get_user_rooms(session["user_id"])
    return render_template("gallery.html", rooms=rooms)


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
    """Delete the stickers the user selected in the gallery."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    item_ids = [i for i in request.form.getlist("item_ids") if i][:MAX_DELETE]
    if not item_ids:
        flash("Select at least one sticker to delete.")
        return redirect(url_for("gallery.gallery"))

    deleted = delete_user_items(session["user_id"], item_ids)
    flash(f"Deleted {deleted} sticker{'s' if deleted != 1 else ''}.")
    return redirect(url_for("gallery.gallery"))
