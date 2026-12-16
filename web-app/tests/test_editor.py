<<<<<<< HEAD
"""Unit tests for editor.py (categories, validation and saving corrections)."""

from unittest.mock import MagicMock

import pytest
import requests

from test_webapp import (  # pylint: disable=unused-import
    ROOM_A,
    fixture_client,
    fixture_mock_db,
)

import editor
import rooms

CATEGORIES = ("furniture", "decor", "lighting")


@pytest.fixture(name="editor_db")
def fixture_editor_db(mock_db, monkeypatch):
    """Point editor.py at the fake database and a fixed category list."""
    monkeypatch.setattr(editor, "get_db", lambda: mock_db)
    monkeypatch.setattr(editor, "get_category_names", lambda: CATEGORIES)
    return mock_db


def fake_response(payload):
    """A stand-in for a successful requests.Response returning `payload`."""
    response = MagicMock()
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def log_in(client, username="editor"):
    """Register (and so log in) a user; return their user id."""
    client.post("/register", data={"username": username, "password": "pw"})
    with client.session_transaction() as sess:
        return sess["user_id"]


def add_room(mock_db, uid, room_id=ROOM_A):
    """Insert one prediction for `uid` with two model-detected items."""
    mock_db.predictions.insert_one(
        {
            "user_id": uid,
            "room_id": room_id,
            "image_size": [200, 100],
            "items": [
                {
                    "id": "lamp",
                    "label": "lamp",
                    "category": "lighting",
                    "bbox": [10, 10, 50, 50],
                    "confidence": 0.9,
                    "image": "b2xk",
                },
                {"id": "gone", "label": "old", "category": "decor", "deleted": True},
            ],
        }
    )


def items_of(mock_db, uid):
    """The user's room items keyed by id."""
    room = mock_db.predictions.find_one({"user_id": uid})
    return {item["id"]: item for item in room["items"]}


# ---------- helpers ----------


def test_get_category_names_asks_ml_client_once(monkeypatch):
    """Categories come from the ML client and are cached after the first call."""
    calls = []

    def fake_get(url, timeout):
        calls.append((url, timeout))
        return fake_response({"categories": list(CATEGORIES)})

    monkeypatch.setattr(editor.requests, "get", fake_get)
    editor.get_category_names.cache_clear()
    try:
        assert editor.get_category_names() == CATEGORIES
        assert editor.get_category_names() == CATEGORIES
    finally:
        editor.get_category_names.cache_clear()
    assert calls == [(f"{editor.ML_CLIENT_URL}/categories", 5)]


@pytest.mark.parametrize(
    "bbox, image_size, expected",
    [
        ([50, 40, 10, 5], None, [10, 5, 50, 40]),  # corners are sorted
        ([-5, -5, 20.4, 20.6], None, [0, 0, 20, 21]),  # clamped at 0 and rounded
        ([150, 50, 500, 500], [200, 100], [150, 50, 200, 100]),  # kept in image
    ],
)
def test_clean_box_normalises(bbox, image_size, expected):
    """Valid boxes are sorted, rounded and kept inside the image."""
    assert editor.clean_box(bbox, image_size) == expected


@pytest.mark.parametrize(
    "bbox",
    [None, [1, 2, 3], [0, 0, "10", 10], [0, 0, True, 10], [0, 0, 3, 50]],
)
def test_clean_box_rejects_bad_boxes(bbox):
    """Non-lists, wrong lengths, non-numbers, booleans and tiny boxes are refused."""
    with pytest.raises(ValueError):
        editor.clean_box(bbox)


def test_clean_label(monkeypatch):
    """Labels are trimmed and length-checked; categories must be known."""
    monkeypatch.setattr(editor, "get_category_names", lambda: CATEGORIES)
    assert editor.clean_label("  sofa ", "furniture") == ("sofa", "furniture")
    for label in ("", "   ", None, "x" * (editor.MAX_LABEL + 1)):
        with pytest.raises(ValueError, match="label"):
            editor.clean_label(label, "furniture")
    with pytest.raises(ValueError, match="category"):
        editor.clean_label("sofa", "spaceship")


def test_make_sticker(mock_db, monkeypatch):  # pylint: disable=unused-argument
    """Stickers are cut by the ML client; no photo or an ML error gives None."""
    assert editor.make_sticker({"room_id": ROOM_A}, [0, 0, 10, 10]) is None

    rooms.save_room_photo(ROOM_A, "uid", b"photo-bytes", "room.png", ".png")
    sent = {}

    def fake_post(url, json, timeout):  # pylint: disable=redefined-outer-name
        sent.update(url=url, json=json, timeout=timeout)
        return fake_response({"image": "c3RpY2tlcg=="})

    monkeypatch.setattr(editor.requests, "post", fake_post)
    assert editor.make_sticker({"room_id": ROOM_A}, [0, 0, 10, 10]) == "c3RpY2tlcg=="
    assert sent["url"] == f"{editor.ML_CLIENT_URL}/sticker"
    assert sent["json"] == {"image": "cGhvdG8tYnl0ZXM=", "bbox": [0, 0, 10, 10]}

    def failing_post(*_args, **_kwargs):
        raise requests.ConnectionError("ml-client is down")

    monkeypatch.setattr(editor.requests, "post", failing_post)
    assert editor.make_sticker({"room_id": ROOM_A}, [0, 0, 10, 10]) is None


# ---------- /api/categories ----------


def test_list_categories(client, monkeypatch):
    """The dropdown gets the category list, or a 502 if the ML client is down."""
    monkeypatch.setattr(editor, "get_category_names", lambda: CATEGORIES)
    res = client.get("/api/categories")
    assert res.status_code == 200
    assert res.get_json() == {"categories": list(CATEGORIES)}

    def unavailable():
        raise requests.ConnectionError("down")

    monkeypatch.setattr(editor, "get_category_names", unavailable)
    res = client.get("/api/categories")
    assert res.status_code == 502
    assert "unavailable" in res.get_json()["error"]


# ---------- /api/corrections ----------


def test_corrections_require_login_and_a_change_list(client, editor_db):
    """Anonymous users get 401; an empty, missing or oversized list gets 400."""
    assert editor_db is not None
    assert client.post("/api/corrections", json={"changes": []}).status_code == 401

    log_in(client)
    too_many = [{"action": "delete", "id": "x"}] * (editor.MAX_CHANGES + 1)
    for body in ({}, {"changes": []}, {"changes": "nope"}, {"changes": too_many}):
        assert client.post("/api/corrections", json=body).status_code == 400
    assert client.post("/api/corrections", data="not json").status_code == 400


def test_corrections_add_update_and_delete(client, editor_db, monkeypatch):
    """A batch of edits is applied to the room and every edit is recorded."""
    uid = log_in(client)
    add_room(editor_db, uid)
    rooms.save_room_photo(ROOM_A, uid, b"photo", "room.png", ".png")
    monkeypatch.setattr(
        editor.requests, "post", lambda *a, **k: fake_response({"image": "bmV3"})
    )

    res = client.post(
        "/api/corrections",
        json={
            "changes": [
                {
                    "action": "add",
                    "room_id": ROOM_A,
                    "label": " rug ",
                    "category": "decor",
                    "bbox": [20, 20, 80, 90],
                },
                {"action": "update", "id": "lamp", "bbox": [0, 0, 30, 30]},
            ]
        },
    )
    assert res.status_code == 200
    body = res.get_json()
    assert body["saved"] == 2
    added_id = body["ids"][0]
    assert body["ids"][1] == "lamp"

    items = items_of(editor_db, uid)
    rug = items[added_id]
    assert rug["label"] == "rug"
    assert rug["source"] == "user"
    assert rug["image"] == "bmV3" and rug["image_stale"] is False
    lamp = items["lamp"]
    assert lamp["bbox"] == [0, 0, 30, 30]
    assert lamp["label"] == "lamp" and lamp["edited"] is True
    assert lamp["image"] == "bmV3" and lamp["image_stale"] is False

    res = client.post(
        "/api/corrections", json={"changes": [{"action": "delete", "id": "lamp"}]}
    )
    assert res.get_json() == {"saved": 1, "ids": ["lamp"]}
    assert items_of(editor_db, uid)["lamp"]["deleted"] is True

    log = list(editor_db.corrections.find({"user_id": uid}).sort("created_at", 1))
    assert [c["action"] for c in log] == ["add", "update", "delete"]
    assert log[0]["before"] is None and log[0]["model_confidence"] is None
    assert log[1]["before"] == {
        "label": "lamp",
        "category": "lighting",
        "bbox": [10, 10, 50, 50],
    }
    assert log[1]["model_confidence"] == 0.9
    assert log[2]["after"] is None


def test_update_without_new_sticker(client, editor_db, monkeypatch):
    """A relabel keeps the old sticker; a moved box with no photo marks it stale."""
    uid = log_in(client)
    add_room(editor_db, uid, room_id="656f0c0c0c0c0c0c0c0c0c0f")  # no photo stored
    posted = []
    monkeypatch.setattr(editor.requests, "post", lambda *a, **k: posted.append(a))

    res = client.post(
        "/api/corrections",
        json={"changes": [{"action": "update", "id": "lamp", "label": "lamp shade"}]},
    )
    assert res.status_code == 200
    lamp = items_of(editor_db, uid)["lamp"]
    assert lamp["label"] == "lamp shade"
    assert lamp["image"] == "b2xk" and "image_stale" not in lamp

    client.post(
        "/api/corrections",
        json={"changes": [{"action": "update", "id": "lamp", "bbox": [0, 0, 40, 40]}]},
    )
    lamp = items_of(editor_db, uid)["lamp"]
    assert lamp["image"] == "b2xk" and lamp["image_stale"] is True
    assert not posted  # no photo, so the ML client was never asked
=======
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
>>>>>>> main


@pytest.mark.parametrize(
    "change, status",
    [
<<<<<<< HEAD
        ("not a dict", 400),
        ({"action": "rename"}, 400),
        ({"action": "add", "room_id": 5}, 400),
        ({"action": "add", "room_id": "656f0c0c0c0c0c0c0c0c0c99"}, 404),
        ({"action": "update", "id": ""}, 400),
        ({"action": "update", "id": "missing"}, 404),
        ({"action": "delete", "id": "gone"}, 404),  # already deleted
        ({"action": "update", "id": "lamp", "category": "spaceship"}, 400),
        ({"action": "update", "id": "lamp", "bbox": [0, 0, 1, 1]}, 400),
    ],
)
def test_corrections_reject_bad_changes(client, editor_db, change, status):
    """One bad change rejects the whole batch and nothing is written."""
    uid = log_in(client)
    add_room(editor_db, uid)
    res = client.post(
        "/api/corrections",
        json={"changes": [{"action": "delete", "id": "lamp"}, change]},
    )
    assert res.status_code == status
    assert "error" in res.get_json()
    assert "deleted" not in items_of(editor_db, uid)["lamp"]
    assert editor_db.corrections.count_documents({}) == 0


def test_other_users_rooms_are_not_found(client, editor_db):
    """Users cannot edit items in someone else's room."""
    add_room(editor_db, "someone-else")
    log_in(client)
    res = client.post(
        "/api/corrections", json={"changes": [{"action": "delete", "id": "lamp"}]}
    )
    assert res.status_code == 404


def test_corrections_502_when_categories_unavailable(client, editor_db, monkeypatch):
    """If the ML client can't list categories, the batch fails with 502."""
    uid = log_in(client)
    add_room(editor_db, uid)

    def unavailable():
        raise requests.ConnectionError("down")

    monkeypatch.setattr(editor, "get_category_names", unavailable)
    res = client.post(
        "/api/corrections",
        json={"changes": [{"action": "update", "id": "lamp", "label": "x"}]},
    )
    assert res.status_code == 502
=======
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
>>>>>>> main
