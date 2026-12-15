"""Serve the web app and forward uploaded images to the ML client."""

# import base64
import logging
import os

# import requests
from flask import (
    Flask,
    abort,
    redirect,
    render_template,
    request,
    session,
    url_for,
)  # jsonify add later
from werkzeug.utils import secure_filename

from auth import auth_bp
from editor import editor_bp
from gallery import gallery_bp

# from db import get_db

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-change-in-prod")
app.config["UPLOAD_EXTENSIONS"] = [".jpg", ".png", ".svg", ".webp"]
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
        return redirect(url_for("auth.login"))

    uploaded_image = request.files["image_file"]
    imagename = secure_filename(uploaded_image.filename)
    if imagename != "":
        image_ext = os.path.splitext(imagename)[1].lower()
        if image_ext not in app.config["UPLOAD_EXTENSIONS"]:
            abort(400)

        # encoded_image = base64.b64encode(uploaded_image.read()).decode("ascii")
        # response = requests.post(
        #     f"{ML_CLIENT_URL}/predict",
        #     json={"image": [encoded_image], "username": session["username"]},
        #     timeout=10,
        # )

        uploaded_image.seek(0)
        uploaded_image.save(imagename)

    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
