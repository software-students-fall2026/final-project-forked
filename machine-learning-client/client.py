"""Run the machine-learning client's Flask API."""

import os

# from datetime import datetime, timezone

from flask import Flask, jsonify  # request too

# from db import get_db

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", os.urandom(24))


@app.get("/health")
def health():
    """Report that the service is running."""
    return jsonify(status="ok")


@app.post("/predict")
def predict():
    """Return a placeholder prediction response."""
    return jsonify({"test": "true"})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=6700)
