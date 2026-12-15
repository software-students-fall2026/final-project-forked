"""Unit tests for the Flask web application (auth, recovery, gallery, upload)."""

import io
from unittest.mock import MagicMock, patch

import mongomock
import mongomock.gridfs
import pytest
import requests

import app as web_app
import auth
from email_service import send_reset_email
import gallery
import rooms

mongomock.gridfs.enable_gridfs_integration()

from datetime import datetime, timezone

ROOM_A = "656f0c0c0c0c0c0c0c0c0c0a"  # same format as a real room id (an ObjectId as a string)


def upload_rooms(mock_db, uid):
    """Three uploads for `uid` plus one from another user."""
    mock_db.predictions.insert_many(
        [
            {   
                "user_id": uid,
                "room_id": ROOM_A,
                "created_at": datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc),
                "items": [
                    {"id": "a", "label": "desk lamp", "category": "decor"},
                    {"id": "b", "label": "old couch", "deleted": True},
                ],
            },
            {   
                "user_id": uid,
                "created_at": datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc),
                "items": [{"id": "c", "label": "armchair", "image": "aW1n"}],
            },
            {   
                "user_id": uid,
                "room_id": "656f0c0c0c0c0c0c0c0c0c0b",
                "created_at": datetime(2026, 12, 3, 9, 30, tzinfo=timezone.utc),
                "items": [{"id": "e", "label": "broken stool", "deleted": True}],
            },
            {"user_id": "someone-else", "items": [{"id": "d", "label": "piano"}]},
        ]
    )

def test_get_user_rooms_groups_items_by_upload(client, mock_db):
    """Items are grouped per upload, newest first; empty and others' rooms are skipped."""
    client.post("/register", data={"username": "roomuser", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    upload_rooms(mock_db, uid)

    rooms = gallery.get_user_rooms(uid)

    # only two rooms: the all-deleted one and the other user's are left out
    assert len(rooms) == 2
    # newest first: the Dec 2 upload, then Dec 1
    assert [r["room_id"] for r in rooms] == [None, ROOM_A]
    # each room holds only its own, non-deleted items
    assert [i["id"] for i in rooms[0]["items"]] == ["c"]
    assert [i["id"] for i in rooms[1]["items"]] == ["a"]

@pytest.fixture(name="mock_db")
def fixture_mock_db(monkeypatch):
    """Provide an isolated in-memory MongoDB database for each test."""
    fake_db = mongomock.MongoClient().db
    monkeypatch.setattr(auth, "get_db", lambda: fake_db)
    monkeypatch.setattr(gallery, "get_db", lambda: fake_db)
    monkeypatch.setattr(rooms, "get_db", lambda: fake_db)
    return fake_db


@pytest.fixture(name="client")
def fixture_client(mock_db):  # pylint: disable=unused-argument
    """Return a Flask test client with testing mode enabled."""
    web_app.app.config["TESTING"] = True
    with web_app.app.test_client() as test_client:
        yield test_client


def test_register_success_with_and_without_email(client, mock_db):
    """Users can register with an optional email or no email at all."""
    res1 = client.post(
        "/register",
        data={"username": "alice", "email": "alice@example.com", "password": "pw1"},
        follow_redirects=True,
    )
    assert res1.status_code == 200
    assert mock_db.users.find_one({"username": "alice"})["email"] == "alice@example.com"

    client.post("/logout")

    res2 = client.post(
        "/register",
        data={"username": "bob", "email": "", "password": "pw2"},
        follow_redirects=True,
    )
    assert res2.status_code == 200
    bob_doc = mock_db.users.find_one({"username": "bob"})
    assert bob_doc is not None
    assert "email" not in bob_doc


def test_register_validation_errors(client):
    """Missing fields, invalid emails, and duplicates flash error messages."""
    res_missing = client.post(
        "/register", data={"username": "", "password": ""}, follow_redirects=True
    )
    assert b"Username and password are required." in res_missing.data

    res_bad_email = client.post(
        "/register",
        data={"username": "bad", "email": "not-an-email", "password": "pw"},
        follow_redirects=True,
    )
    assert b"Please enter a valid email address." in res_bad_email.data

    client.post(
        "/register",
        data={"username": "taken", "email": "taken@example.com", "password": "pw"},
    )
    client.post("/logout")

    res_dup_user = client.post(
        "/register",
        data={"username": "taken", "email": "other@example.com", "password": "pw"},
        follow_redirects=True,
    )
    assert b"Username already taken." in res_dup_user.data

    res_dup_email = client.post(
        "/register",
        data={"username": "other", "email": "taken@example.com", "password": "pw"},
        follow_redirects=True,
    )
    assert b"Email already registered." in res_dup_email.data


def test_login_and_logout(client):
    """Valid credentials log the user in; invalid credentials fail; logout clears session."""
    client.post("/register", data={"username": "sam", "password": "secret"})
    client.post("/logout")

    bad_login = client.post(
        "/login",
        data={"username": "sam", "password": "wrong"},
        follow_redirects=True,
    )
    assert b"Invalid username or password." in bad_login.data

    good_login = client.post(
        "/login",
        data={"username": "sam", "password": "secret"},
        follow_redirects=True,
    )
    assert good_login.status_code == 200
    with client.session_transaction() as sess:
        assert sess["username"] == "sam"

    client.post("/logout")
    with client.session_transaction() as sess:
        assert "username" not in sess


def test_password_reset_end_to_end(client, caplog):
    """Requesting a reset logs a working token link that updates the password."""
    client.post(
        "/register",
        data={"username": "resetuser", "email": "reset@example.com", "password": "old"},
    )
    client.post("/logout")

    with caplog.at_level("INFO"):
        res_forgot = client.post(
            "/forgot-password",
            data={"email": "reset@example.com"},
            follow_redirects=True,
        )
    assert b"If an account with that email exists" in res_forgot.data

    reset_urls = [
        rec.getMessage().split(": ", 1)[1]
        for rec in caplog.records
        if "Password reset link for reset@example.com:" in rec.getMessage()
    ]
    assert len(reset_urls) == 1
    reset_path = reset_urls[0].split("http://localhost", 1)[1]

    res_get = client.get(reset_path)
    assert res_get.status_code == 200

    res_post = client.post(
        reset_path, data={"password": "newpassword"}, follow_redirects=True
    )
    assert b"Your password has been updated." in res_post.data

    # Old password fails, new password succeeds
    fail_login = client.post(
        "/login",
        data={"username": "resetuser", "password": "old"},
        follow_redirects=True,
    )
    assert b"Invalid username or password." in fail_login.data

    ok_login = client.post(
        "/login",
        data={"username": "resetuser", "password": "newpassword"},
    )
    assert ok_login.status_code == 302


def test_invalid_reset_token_rejected(client):
    """Tampered or invalid reset tokens redirect back to /forgot-password."""
    res = client.get("/reset-password/not-a-valid-token", follow_redirects=True)
    assert b"That reset link is invalid or has expired." in res.data


def test_send_reset_email_smtp(monkeypatch):
    """When MAIL_USERNAME and MAIL_PASSWORD are set, SMTP is invoked."""
    monkeypatch.setenv("MAIL_USERNAME", "sender@example.com")
    monkeypatch.setenv("MAIL_PASSWORD", "app-password")
    mock_smtp = MagicMock()

    with patch("email_service.smtplib.SMTP", return_value=mock_smtp):
        send_reset_email("user@example.com", "http://localhost/reset-password/tok")

    smtp_conn = mock_smtp.__enter__.return_value
    smtp_conn.starttls.assert_called_once()
    smtp_conn.login.assert_called_once_with("sender@example.com", "app-password")
    smtp_conn.send_message.assert_called_once()


def test_gallery_requires_login_and_shows_items(client, mock_db):
    """Unauthenticated users redirect to login; logged-in users see their items."""
    anon = client.get("/gallery")
    assert anon.status_code == 302
    assert "/login" in anon.headers["Location"]

    client.post("/register", data={"username": "galuser", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]

    upload_rooms(mock_db, uid)
    authed = client.get("/gallery")
    assert authed.status_code == 200
    page = authed.get_data(as_text=True)

    # two room sections, newest first
    assert page.count('class="room"') == 2
    assert page.index("armchair") < page.index("desk lamp")
    # only the room with a room_id gets a photo
    assert f"/rooms/{ROOM_A}/photo" in page
    assert page.count("/photo") == 1
    # header shows the date and sticker count
    assert "Dec 01, 2026" in page
    assert "1 sticker<" in page or "1 sticker\n" in page
    # stickers still render, and hidden ones stay hidden
    assert "data:image/png;base64,aW1n" in page
    assert "old couch" not in page and "broken stool" not in page
    assert "piano" not in page


def test_gallery_delete_selected_items(client, mock_db):
    """Users can delete their selected stickers, but not other users' stickers."""
    anon = client.post("/gallery/delete", data={"item_ids": ["a"]})
    assert anon.status_code == 302 and "/login" in anon.headers["Location"]

    client.post("/register", data={"username": "deluser", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    mock_db.predictions.insert_many(
        [
            {
                "user_id": uid,
                "created_at": datetime(2026, 12, 3, 9, 30, tzinfo=timezone.utc),
                "items": [
                    {"id": "a", "label": "desk lamp"},
                    {"id": "b", "label": "armchair"},
                    {"id": "c", "label": "bookshelf"},
                ],
            },
            {"user_id": "someone-else", "items": [{"id": "d", "label": "piano"}]},
        ]
    )

    resp = client.post(
        "/gallery/delete",
        data={"item_ids": ["a", "c", "d", "missing"]},
        follow_redirects=True,
    )
    page = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert (
        "Deleted 2 stickers." in page
    )  # "d" is another user's, "missing" doesn't exist
    assert "armchair" in page
    assert "desk lamp" not in page and "bookshelf" not in page

    mine = mock_db.predictions.find_one({"user_id": uid})["items"]
    assert [i.get("deleted", False) for i in mine] == [True, False, True]
    other = mock_db.predictions.find_one({"user_id": "someone-else"})["items"][0]
    assert not other.get("deleted")

    empty = client.post("/gallery/delete", data={}, follow_redirects=True)
    assert "Select at least one sticker" in empty.get_data(as_text=True)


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


def test_upload_saves_room_photo_and_serves_it_to_owner(client, monkeypatch):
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

    assert client.get("/rooms/not-an-id/photo").status_code == 404
    client.post("/logout")
    assert client.get(f"/rooms/{room_id}/photo").status_code == 401
    client.post("/register", data={"username": "otheruser", "password": "pw"})
    assert client.get(f"/rooms/{room_id}/photo").status_code == 404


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
