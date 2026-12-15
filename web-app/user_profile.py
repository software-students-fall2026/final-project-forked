"""Profile page for the logged in user."""

from bson import ObjectId
from flask import Blueprint, redirect, render_template, session, url_for

from db import get_db

profile_bp = Blueprint("profile", __name__)

@profile_bp.route("/profile")
def profile():
    """Show the profile page."""
    if "user_id" not in session:
        return redirect(url_for("auth.login"))

    user = get_db().users.find_one({"_id": ObjectId(session["user_id"])})

    return render_template(
        "profile.html",
        username=user["username"],
        email=user.get("email"),
        joined=user["_id"].generation_time,
    )