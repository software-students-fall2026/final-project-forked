"""Authentication routes (register, login, logout)."""

import re

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db

auth_bp = Blueprint("auth", __name__)
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Register a new user account."""
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        users = get_db().users

        if not username or not email or not password:
            flash("Username, email, and password are required.")
            return redirect(url_for("auth.register"))

        if not EMAIL_REGEX.match(email):
            flash("Please enter a valid email address.")
            return redirect(url_for("auth.register"))

        if users.find_one({"username": username}):
            flash("Username already taken.")
            return redirect(url_for("auth.register"))

        if users.find_one({"email": email}):
            flash("Email already registered.")
            return redirect(url_for("auth.register"))

        result = users.insert_one(
            {
                "username": username,
                "email": email,
                "password_hash": generate_password_hash(password),
            }
        )
        session["username"] = username
        session["email"] = email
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
