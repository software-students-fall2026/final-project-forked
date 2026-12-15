"""Profile page for the logged in user."""

from bson import ObjectId
from flask import Blueprint, redirect, render_template, session, url_for

from db import get_db

profile_bp = Blueprint("profile", __name__)

def count_rooms_and_stickers(user_id):
    """Count the user's rooms and stickers, skipping deleted ones."""
    room_count = 0
    sticker_count = 0

    # only get the deleted field because the images are big
    predictions = get_db().predictions.find({"user_id": user_id}, {"items.deleted": 1})

    for prediction in predictions:
        stickers = 0
        for item in prediction.get("items", []):
            if not item.get("deleted"):
                stickers += 1

        # the gallery hides empty rooms so don't count them here either
        if stickers > 0:
            room_count += 1
            sticker_count += stickers

    return room_count, sticker_count

@profile_bp.route("/profile")
def profile():
    """Show the profile page."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    user_id = session["user_id"]
    user = get_db().users.find_one({"_id": ObjectId(user_id)})

    room_count, sticker_count = count_rooms_and_stickers(user_id)
    
    return render_template(
        "profile.html",
        username=user["username"],
        email=user.get("email"),
        joined=user["_id"].generation_time,
        room_count=room_count,
        sticker_count=sticker_count,
    )