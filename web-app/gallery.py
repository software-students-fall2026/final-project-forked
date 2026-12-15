"""Gallery routes: show the items detected in a user's room photos."""

from flask import Blueprint, redirect, render_template, session, url_for

from db import get_db

gallery_bp = Blueprint("gallery", __name__)


def get_user_items(user_id):
    """Return the user's items that weren't deleted, newest photo first."""
    photos = get_db().predictions.find({"user_id": user_id}).sort("created_at", -1)
    return [
        item
        for photo in photos
        for item in photo.get("items", [])
        if not item.get("deleted")
    ]


@gallery_bp.route("/gallery")
def gallery():
    """Render the logged-in user's gallery."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    items = get_user_items(session["user_id"])
    return render_template("gallery.html", items=items)
