"""Profile page for the logged in user."""

from bson import ObjectId
from bson.errors import InvalidId
from flask import Blueprint, abort, redirect, render_template, session, url_for

from db import get_db
from gallery import get_user_rooms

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


def show_profile(user):
    """Render the profile page for a user, including all of their rooms."""
    user_id = str(user["_id"])
    rooms = get_user_rooms(user_id)
    room_count = len(rooms)
    sticker_count = sum(len(room["items"]) for room in rooms)

    is_me = user_id == session["user_id"]
    email = user.get("email") if is_me else None

    return render_template(
        "profile.html",
        is_me=is_me,
        username=user["username"],
        email=email,
        joined=user["_id"].generation_time,
        room_count=room_count,
        sticker_count=sticker_count,
        rooms=rooms,
    )


@profile_bp.route("/profile")
def profile():
    """Show the profile page."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    user_id = session["user_id"]
    user = get_db().users.find_one({"_id": ObjectId(user_id)})

    return show_profile(user)


@profile_bp.route("/users")
def user_list():
    """List all the users."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    users = list(get_db().users.find({}, {"username": 1}))
    return render_template("users.html", users=users)


@profile_bp.route("/users/<user_id>")
def user_profile(user_id):
    """Show the profile of any user."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    try:
        user = get_db().users.find_one({"_id": ObjectId(user_id)})
    except InvalidId:
        abort(404)

    if user is None:
        abort(404)

    return show_profile(user)
