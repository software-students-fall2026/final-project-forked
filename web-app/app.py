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

# from db import get_db

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-in-prod")
app.config["UPLOAD_EXTENSIONS"] = [".jpg", ".jpeg", ".png", ".svg", ".webp"]
app.logger.setLevel(logging.INFO)
app.register_blueprint(auth_bp)
app.register_blueprint(gallery_bp)
app.register_blueprint(editor_bp)

ML_CLIENT_URL = os.getenv("ML_CLIENT_URL", "http://localhost:6700")


@app.route("/")
def index():
    """Render the home page."""
    return render_template("index.html", username=session.get("username"))


@app.route("/api/upload", methods=["POST", "GET"])
def upload_image():
    """Forward an uploaded image to the ML client, then save it locally."""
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
    try:
        response = requests.post(
            f"{ML_CLIENT_URL}/predict",
            json={
                "image": [encoded_image],
                "user_id": session.get("user_id"),
            },
            timeout=30,
        )

        response.raise_for_status()
        data = response.json()
    except requests.RequestException:
        app.logger.exception("ML client request failed")
        return jsonify(error="Unable to process image."), 502

    uploaded_image.seek(0)
    uploaded_image.save(imagename)

    return jsonify(data)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
