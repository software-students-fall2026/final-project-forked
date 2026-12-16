"""Serve the web app and forward uploaded images to the ML client."""

import base64
import logging
import os

import requests
from flask import (
    Flask,
    # abort,
    # redirect,
    render_template,
    request,
    session,
    # url_for,
    jsonify,
)
from werkzeug.utils import secure_filename

from auth import auth_bp
from editor import editor_bp
from gallery import gallery_bp
from rooms import new_room_id, rooms_bp, save_room_photo
from stickers import stickers_bp
from user_profile import profile_bp

# from db import get_db

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-in-prod")
# .svg isn't allowed: the ML client (OpenCV) can't read it, and stored SVGs
# could run scripts when served back from our own site.
app.config["UPLOAD_EXTENSIONS"] = [".jpg", ".jpeg", ".png", ".webp"]
app.logger.setLevel(logging.INFO)
app.register_blueprint(auth_bp)
app.register_blueprint(gallery_bp)
app.register_blueprint(editor_bp)
app.register_blueprint(rooms_bp)
app.register_blueprint(profile_bp)
app.register_blueprint(stickers_bp)

ML_CLIENT_URL = os.getenv("ML_CLIENT_URL", "http://localhost:6700")


@app.route("/")
def index():
    """Render the home page."""
    return render_template("index.html", username=session.get("username"))


@app.route("/api/upload", methods=["POST", "GET"])
def upload_image():
    """Send an uploaded room photo to the ML client, then store the photo.

    The photo gets a room id, which the ML client saves on its prediction, so
    each detected item links back to the stored photo. The photo is only
    stored once detection succeeded, so failed uploads leave nothing behind.
    """
    if "username" not in session:
        return jsonify(error="Please log in first."), 401

    uploaded_image = request.files["image_file"]

    if not uploaded_image or not secure_filename(uploaded_image.filename):
        return jsonify(error="No image uploaded."), 400

    imagename = secure_filename(uploaded_image.filename)

    image_ext = os.path.splitext(imagename)[1].lower()
    if image_ext not in app.config["UPLOAD_EXTENSIONS"]:
        return jsonify(error="Invalid image format."), 400

    image_data = uploaded_image.read()

    if not image_data:
        return jsonify(error="Image is empty."), 400

    encoded_image = base64.b64encode(image_data).decode("ascii")
    room_id = new_room_id()
    try:
        response = requests.post(
            f"{ML_CLIENT_URL}/predict",
            json={
                "image": [encoded_image],
                "user_id": session.get("user_id"),
                "room_id": room_id,
            },
            timeout=30,
        )

        response.raise_for_status()
        data = response.json()
    except requests.RequestException:
        app.logger.exception("ML client request failed")
        return jsonify(error="Unable to process image."), 502

    save_room_photo(room_id, session.get("user_id"), image_data, imagename, image_ext)

    return jsonify({**data, "room_id": room_id})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("WEB_APP_PORT", "5000")))
