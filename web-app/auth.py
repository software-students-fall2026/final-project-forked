"""Authentication routes (register, login, logout, password recovery)."""

import re

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db
from email_service import generate_reset_token, send_reset_email, verify_reset_token

auth_bp = Blueprint("auth", __name__)
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+$")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new user account."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        users = get_db().users

        if not username or not password:
            flash("Username and password are required.")
            return redirect(url_for("auth.register"))

        if email and not EMAIL_REGEX.match(email):
            flash("Please enter a valid email address.")
            return redirect(url_for("auth.register"))

        if users.find_one({"username": username}):
            flash("Username already taken.")
            return redirect(url_for("auth.register"))

        if email and users.find_one({"email": email}):
            flash("Email already registered.")
            return redirect(url_for("auth.register"))

        user_doc = {
            "username": username,
            "password_hash": generate_password_hash(password),
        }
        if email:
            user_doc["email"] = email

        result = users.insert_one(user_doc)
        session["username"] = username
        session["email"] = email or None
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
        session["email"] = user.get("email")
        session["user_id"] = str(user["_id"])
        return redirect(url_for("index"))

    return render_template("login.html")


@auth_bp.route("/logout", methods=["POST"])
def logout():
    """Clear the active user session."""
    session.clear()
    return redirect(url_for("index"))


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    """Send a password reset link if the submitted email exists."""
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        if not email or not EMAIL_REGEX.match(email):
            flash("Please enter a valid email address.")
            return redirect(url_for("auth.forgot_password"))

        user = get_db().users.find_one({"email": email})
        if user:
            token = generate_reset_token(email)
            reset_url = url_for("auth.reset_password", token=token, _external=True)
            send_reset_email(email, reset_url)

        flash("If an account with that email exists, a reset link has been sent.")
        return redirect(url_for("auth.login"))

    return render_template("forgot_password.html")


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    """Validate a reset token and update the user's password."""
    email = verify_reset_token(token)
    if not email:
        flash("That reset link is invalid or has expired.")
        return redirect(url_for("auth.forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        if not password:
            flash("New password is required.")
            return redirect(url_for("auth.reset_password", token=token))

        get_db().users.update_one(
            {"email": email},
            {"$set": {"password_hash": generate_password_hash(password)}},
        )
        flash("Your password has been updated. Please log in.")
        return redirect(url_for("auth.login"))

    return render_template("reset_password.html", token=token)
