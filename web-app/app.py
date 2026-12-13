"""Serve the web app and forward uploaded images to the ML client."""

# import base64
import os

# import requests

from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    abort,
)  # jsonify add later
from werkzeug.utils import secure_filename

# from db import get_db

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", os.urandom(24))
app.config["UPLOAD_EXTENSIONS"] = [".jpg", ".png", ".svg", "webp"]

ML_CLIENT_URL = os.getenv("ML_CLIENT_URL", "http://localhost:6700")


@app.route("/")
def index():
    """Render the home page."""
    return render_template("index.html")


@app.route("/api/upload", methods=["POST", "GET"])
def upload_image():
    """Forward an uploaded image to the ML client, then save it locally."""
    uploaded_image = request.files["image_file"]
    imagename = secure_filename(uploaded_image.filename)
    if imagename != "":
        image_ext = os.path.splitext(imagename)[1]
        if image_ext not in app.config["UPLOAD_EXTENSIONS"]:
            abort(400)

        # encoded_image = base64.b64encode(uploaded_image.read()).decode("ascii")
        # response = requests.post(
        #     f"{ML_CLIENT_URL}/predict",
        #     json={"image": [encoded_image]},
        #     timeout=10,
        # )

        uploaded_image.seek(0)
        uploaded_image.save(imagename)

    return redirect(url_for("index"))


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
