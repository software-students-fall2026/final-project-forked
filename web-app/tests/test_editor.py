"""Test the editor API with in-memory rooms and simulated ML responses."""

from io import BytesIO
from unittest.mock import Mock

import mongomock
import pytest
import requests
from flask import Flask

import editor


@pytest.fixture(name="api")
def editor_client(monkeypatch):
    """Isolate the database, HTTP requests and cached categories for each test."""
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY="testing")
    app.register_blueprint(editor.editor_bp)
    db = mongomock.MongoClient().test_db
    item = {"id": "a", "label": "chair", "category": "seating", "bbox": [0, 0, 20, 20]}
    db.predictions.insert_one(
        {"user_id": "me", "room_id": "r", "image_size": [80, 60], "items": [item]}
    )
    db.predictions.insert_one(
        {"user_id": "bob", "room_id": "private", "items": [{"id": "b"}]}
    )
    monkeypatch.setattr(editor, "get_db", lambda: db)
    monkeypatch.setattr(editor, "find_room_photo", lambda _: BytesIO(b"photo"))
    http = Mock(RequestException=requests.RequestException)
    http.get.return_value.json.return_value = {"categories": ["seating", "decor"]}
    http.post.return_value.json.return_value = {"image": "png"}
    monkeypatch.setattr(editor, "requests", http)
    editor.get_category_names.cache_clear()
    client = app.test_client()
    with client.session_transaction() as session:
        session["user_id"] = "me"
    yield client, db, http
    editor.get_category_names.cache_clear()


def test_categories(api):
    """Recover from a failed category request and cache the successful result."""
    client, _, http = api
    http.get.side_effect = requests.Timeout()
    assert client.get("/api/categories").status_code == 502
    http.get.side_effect = None
    for _ in range(2):
        assert client.get("/api/categories").get_json()["categories"] == [
            "seating",
            "decor",
        ]
    assert http.get.call_count == 2


def test_add_update_delete(api):
    """Check normalized coordinates, the saved sticker and all three audit entries."""
    client, db, http = api
    add = {
        "action": "add",
        "room_id": "r",
        "label": " lamp ",
        "category": "decor",
        "bbox": [100, 30.8, -2, 5],
    }
    update = {"action": "update", "id": "a", "label": "stool"}
    response = client.post("/api/corrections", json={"changes": [add, update]})
    assert response.status_code == 200
    chair, lamp = db.predictions.find_one({"room_id": "r"})["items"]
    assert response.get_json() == {"saved": 2, "ids": [lamp["id"], "a"]}
    assert chair["label"] == "stool" and chair["edited"]
    assert lamp["label"] == "lamp" and lamp["image"] == "png"
    assert lamp["bbox"] == [0, 5, 80, 31]
    http.post.assert_called_once()
    delete = {"action": "delete", "id": lamp["id"]}
    assert (
        client.post("/api/corrections", json={"changes": [delete]}).status_code == 200
    )
    assert db.predictions.find_one({"room_id": "r"})["items"][1]["deleted"]
    logs = {entry["action"]: entry for entry in db.corrections.find()}
    assert logs["add"]["before"] is None
    assert logs["update"]["before"]["label"] == "chair"
    assert logs["update"]["after"]["label"] == "stool"
    assert logs["delete"]["after"] is None


@pytest.mark.parametrize(
    "change, status",
    [
        ({"action": "delete", "id": "b"}, 404),
        ({"action": "add", "room_id": "private"}, 404),
        ({"action": "update", "id": "a", "label": " "}, 400),
        ({"action": "update", "id": "a", "category": "invalid"}, 400),
        ({"action": "update", "id": "a", "bbox": [True, 0, 10, 10]}, 400),
        ({"action": "update", "id": "a", "bbox": [0, 0, 4, 10]}, 400),
        ({"action": "unknown"}, 400),
        (None, 400),
    ],
)
def test_rejected_batch(api, change, status):
    """An invalid second change must prevent the first deletion from being saved."""
    client, db, _ = api
    before = list(db.predictions.find())
    changes = [{"action": "delete", "id": "a"}, change]
    response = client.post("/api/corrections", json={"changes": changes})
    assert response.status_code == status
    assert list(db.predictions.find()) == before
    assert db.corrections.count_documents({}) == 0


def test_login_required(api):
    """Reject a valid edit when the user's session has expired."""
    client, db, _ = api
    with client.session_transaction() as session:
        session.clear()
    payload = {"changes": [{"action": "delete", "id": "a"}]}
    assert client.post("/api/corrections", json=payload).status_code == 401
    assert db.corrections.count_documents({}) == 0
