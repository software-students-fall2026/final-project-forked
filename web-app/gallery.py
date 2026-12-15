"""Gallery routes: show the items detected in a user's room photos."""

from flask import Blueprint, redirect, render_template, session, url_for

from db import get_db

gallery_bp = Blueprint("gallery", __name__)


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


@gallery_bp.route("/gallery")
def gallery():
    """Render the logged-in user's gallery."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    items = get_user_items(session["user_id"])
    return render_template("gallery.html", items=items)
