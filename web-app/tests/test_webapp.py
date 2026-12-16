"""Unit tests for the Flask web application (auth, recovery, upload)."""

import io
from unittest.mock import MagicMock

import mongomock
import mongomock.gridfs
import pytest
import requests

import app as web_app
import auth
import gallery
import rooms
import stickers

mongomock.gridfs.enable_gridfs_integration()

ROOM_A = "656f0c0c0c0c0c0c0c0c0c0a"  # same format as a real room id (an ObjectId as a string)


@pytest.fixture(name="mock_db")
def fixture_mock_db(monkeypatch):
    """Provide an isolated in-memory MongoDB database for each test."""
    fake_db = mongomock.MongoClient().db
    monkeypatch.setattr(auth, "get_db", lambda: fake_db)
    monkeypatch.setattr(gallery, "get_db", lambda: fake_db)
    monkeypatch.setattr(rooms, "get_db", lambda: fake_db)
    monkeypatch.setattr(stickers, "get_db", lambda: fake_db)
    return fake_db


@pytest.fixture(name="client")
def fixture_client(mock_db):  # pylint: disable=unused-argument
    """Return a Flask test client with testing mode enabled."""
    web_app.app.config["TESTING"] = True
    with web_app.app.test_client() as test_client:
        yield test_client


def test_upload_image_validation(client):
    """Upload requires login and rejects missing, disallowed or empty files."""
    anon = client.post("/api/upload")
    assert anon.status_code == 401

    client.post("/register", data={"username": "upuser", "password": "pw"})
    for name, data in [("malware.exe", b"data"), ("drawing.svg", b"<svg/>")]:
        bad = client.post(
            "/api/upload",
            data={"image_file": (io.BytesIO(data), name)},
            content_type="multipart/form-data",
        )
        assert bad.status_code == 400
    empty = client.post(
        "/api/upload",
        data={"image_file": (io.BytesIO(b""), "room.jpg")},
        content_type="multipart/form-data",
    )
    assert empty.status_code == 400


def fake_ml_response(results):
    """A stand-in for the ML client's /predict response."""
    response = MagicMock()
    response.json.return_value = {"results": results}
    return response


def test_upload_saves_room_photo_and_serves_it_to_logged_in_users(client, monkeypatch):
    """A successful upload stores the photo under a room id sent to the ML client."""
    client.post("/register", data={"username": "photouser", "password": "pw"})
    sent = {}

    def fake_post(url, json, timeout):  # pylint: disable=redefined-outer-name
        sent.update(url=url, json=json, timeout=timeout)
        return fake_ml_response([[{"id": "x", "label": "bed"}]])

    monkeypatch.setattr(web_app.requests, "post", fake_post)
    resp = client.post(
        "/api/upload",
        data={"image_file": (io.BytesIO(b"fake-jpg-bytes"), "my room.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    body = resp.get_json()
    room_id = body["room_id"]
    assert body["results"] == [[{"id": "x", "label": "bed"}]]
    assert sent["url"].endswith("/predict")
    assert sent["json"]["room_id"] == room_id

    photo = client.get(f"/rooms/{room_id}/photo")
    assert photo.status_code == 200
    assert photo.data == b"fake-jpg-bytes"
    assert photo.mimetype == "image/jpeg"
    assert photo.headers["X-Content-Type-Options"] == "nosniff"
    assert photo.headers["Cache-Control"] == "private, max-age=3600"

    assert client.get("/rooms/not-an-id/photo").status_code == 404
    client.post("/logout")
    assert client.get(f"/rooms/{room_id}/photo").status_code == 401
    # photos are shown in the public gallery, so other logged-in users can see them
    client.post("/register", data={"username": "otheruser", "password": "pw"})
    assert client.get(f"/rooms/{room_id}/photo").status_code == 200


def test_upload_failure_stores_no_photo(client, mock_db, monkeypatch):
    """If the ML client fails, the upload returns 502 and no photo is kept."""
    client.post("/register", data={"username": "failuser", "password": "pw"})

    def failing_post(*_args, **_kwargs):
        raise requests.ConnectionError("ml-client is down")

    monkeypatch.setattr(web_app.requests, "post", failing_post)
    resp = client.post(
        "/api/upload",
        data={"image_file": (io.BytesIO(b"fake-jpg-bytes"), "room.jpg")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 502
    assert mock_db["room_photos.files"].count_documents({}) == 0
