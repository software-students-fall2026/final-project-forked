"""Authentication routes (register, login, logout)."""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new user account."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        users = get_db().users

        if not username or not password:
            flash("Username and password are required.")
            return redirect(url_for("auth.register"))

        if users.find_one({"username": username}):
            flash("Username already taken.")
            return redirect(url_for("auth.register"))

        result = users.insert_one(
            {
                "username": username,
                "password_hash": generate_password_hash(password),
            }
        )
        session["username"] = username
        session["user_id"] = str(result.inserted_id)
        return redirect(url_for("index"))

    return render_template("register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an existing user."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = get_db().users.find_one({"username": username})

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid username or password.")
            return redirect(url_for("auth.login"))

        session["username"] = username
        session["user_id"] = str(user["_id"])
        return redirect(url_for("index"))

    return render_template("login.html")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Clear the active user session."""
    session.clear()
    return redirect(url_for("index"))
