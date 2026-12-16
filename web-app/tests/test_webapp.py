"""Unit tests for the Flask web application (auth, recovery, gallery, upload)."""

import base64
import io
from datetime import datetime, timezone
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
import stickers

mongomock.gridfs.enable_gridfs_integration()

ROOM_A = "656f0c0c0c0c0c0c0c0c0c0a"  # same format as a real room id (an ObjectId as a string)


def upload_rooms(mock_db, uid):
    """Three uploads for `uid` plus one from another user.

    Returns the predictions' ids as strings, in insertion order: [Dec 1 room
    with photo, Dec 2 room without photo, Dec 3 all-deleted room, other user's].
    """
    result = mock_db.predictions.insert_many(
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
    return [str(i) for i in result.inserted_ids]


def test_get_user_rooms_groups_items_by_upload(client, mock_db):
    """Items are grouped per upload, newest first; empty and others' rooms are skipped."""
    client.post("/register", data={"username": "roomuser", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    upload_rooms(mock_db, uid)

    user_rooms = gallery.get_user_rooms(uid)

    # only two rooms: the all-deleted one and the other user's are left out
    assert len(user_rooms) == 2
    # newest first: the Dec 2 upload, then Dec 1
    assert [r["room_id"] for r in user_rooms] == [None, ROOM_A]
    # each room holds only its own, non-deleted items
    assert [i["id"] for i in user_rooms[0]["items"]] == ["c"]
    assert [i["id"] for i in user_rooms[1]["items"]] == ["a"]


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


def test_gallery_lists_rooms(client, mock_db):
    """The gallery lists the user's rooms, newest first, each linking to its page."""
    anon = client.get("/gallery")
    assert anon.status_code == 302
    assert "/login" in anon.headers["Location"]

    client.post("/register", data={"username": "galuser", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    dec1, dec2, emptied, other = upload_rooms(mock_db, uid)

    page = client.get("/gallery").get_data(as_text=True)

    # two room cards, newest first; the emptied room and other user's are hidden
    assert page.count('class="room-card"') == 2
    assert page.index(f"/gallery/rooms/{dec2}") < page.index(f"/gallery/rooms/{dec1}")
    assert f"/gallery/rooms/{emptied}" not in page
    assert f"/gallery/rooms/{other}" not in page
    # only the room with a room_id shows its photo
    assert f"/rooms/{ROOM_A}/photo" in page
    assert page.count("/photo") == 1
    assert "No photo saved" in page
    # date, sticker count and sticker previews
    assert "Dec 01, 2026" in page and "Dec 02, 2026" in page
    assert page.count("1 sticker<") == 2
    assert "data:image/png;base64,aW1n" in page


def test_room_page_shows_only_that_rooms_stickers(client, mock_db):
    """A room page shows its own photo and stickers, and only to its owner."""
    client.post("/register", data={"username": "roompage", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    dec1, dec2, emptied, other = upload_rooms(mock_db, uid)

    page = client.get(f"/gallery/rooms/{dec1}").get_data(as_text=True)
    assert f"/rooms/{ROOM_A}/photo" in page
    assert "desk lamp" in page
    assert "armchair" not in page  # another room's sticker
    assert "old couch" not in page  # deleted
    assert f'name="room_key" value="{dec1}"' in page

    no_photo = client.get(f"/gallery/rooms/{dec2}").get_data(as_text=True)
    assert "armchair" in no_photo and "/photo" not in no_photo

    all_deleted = client.get(f"/gallery/rooms/{emptied}").get_data(as_text=True)
    assert "have been deleted" in all_deleted

    assert client.get(f"/gallery/rooms/{other}").status_code == 404
    assert client.get("/gallery/rooms/not-an-id").status_code == 404
    client.post("/logout")
    logged_out = client.get(f"/gallery/rooms/{dec1}")
    assert logged_out.status_code == 302 and "/login" in logged_out.headers["Location"]


def test_decorate_page_for_own_and_public_rooms_with_photos(client, mock_db):
    """The decorate editor opens for any user's room that has a stored photo."""
    other_oid = mock_db.users.insert_one({"username": "alice"}).inserted_id
    other_uid = str(other_oid)

    client.post("/register", data={"username": "decorator", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    dec1, dec2, _, _ = upload_rooms(mock_db, uid)
    other_with_photo = str(
        mock_db.predictions.insert_one(
            {
                "user_id": other_uid,
                "room_id": "656f0c0c0c0c0c0c0c0c0c0c",
                "items": [{"id": "z", "label": "rug"}],
            }
        ).inserted_id
    )

    page = client.get(f"/gallery/rooms/{dec1}/decorate")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert f'data-photo="/rooms/{ROOM_A}/photo"' in html
    assert f'data-room-key="{dec1}"' in html
    assert 'id="decorate-canvas"' in html
    assert "js/decorate.js" in html and "css/decorate.css" in html
    assert f'href="/gallery/rooms/{dec1}"' in html

    # the room page links to the editor only when there is a photo to decorate
    assert f"/gallery/rooms/{dec1}/decorate" in client.get(
        f"/gallery/rooms/{dec1}"
    ).get_data(as_text=True)

    # another user's room with a photo also opens in the decorator and links back to public_room
    pub_decorate = client.get(f"/gallery/rooms/{other_with_photo}/decorate")
    assert pub_decorate.status_code == 200
    pub_html = pub_decorate.get_data(as_text=True)
    assert f'href="/gallery/public/{other_with_photo}"' in pub_html
    assert "@alice" in pub_html or "alice" in pub_html

    # public_room page also exposes the "Decorate this room" link
    assert f"/gallery/rooms/{other_with_photo}/decorate" in client.get(
        f"/gallery/public/{other_with_photo}"
    ).get_data(as_text=True)

    assert client.get(f"/gallery/rooms/{dec2}/decorate").status_code == 404  # no photo
    assert client.get("/gallery/rooms/not-an-id/decorate").status_code == 404
    client.post("/logout")
    logged_out = client.get(f"/gallery/rooms/{dec1}/decorate")
    assert logged_out.status_code == 302 and "/login" in logged_out.headers["Location"]


def test_gallery_delete_selected_items(client, mock_db):
    """Users can delete their selected stickers, but not other users' stickers."""
    anon = client.post("/gallery/delete", data={"item_ids": ["a"]})
    assert anon.status_code == 302 and "/login" in anon.headers["Location"]

    client.post("/register", data={"username": "deluser", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    result = mock_db.predictions.insert_many(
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
    mine_key, other_key = (str(i) for i in result.inserted_ids)

    resp = client.post(
        "/gallery/delete",
        data={"item_ids": ["a", "c", "d", "missing"], "room_key": mine_key},
    )
    # back to the room the stickers were deleted from
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith(f"/gallery/rooms/{mine_key}")
    page = client.get(resp.headers["Location"]).get_data(as_text=True)
    # "d" is another user's and "missing" doesn't exist, so only 2 are deleted
    assert "Deleted 2 stickers." in page
    assert "armchair" in page
    assert "desk lamp" not in page and "bookshelf" not in page

    mine = mock_db.predictions.find_one({"user_id": uid})["items"]
    assert [i.get("deleted", False) for i in mine] == [True, False, True]
    other = mock_db.predictions.find_one({"user_id": "someone-else"})["items"][0]
    assert not other.get("deleted")

    # nothing selected: message, and still back to the room
    empty = client.post("/gallery/delete", data={"room_key": mine_key})
    assert empty.headers["Location"].endswith(f"/gallery/rooms/{mine_key}")
    assert "Select at least one sticker" in client.get(
        empty.headers["Location"]
    ).get_data(as_text=True)

    # someone else's room, or no room: back to the room list instead
    for data in ({"item_ids": ["b"], "room_key": other_key}, {"item_ids": ["b"]}):
        resp = client.post("/gallery/delete", data=data)
        assert resp.headers["Location"].endswith("/gallery")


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


PNG_BYTES = b"\x89PNG\r\n\x1a\nfake-sticker"
PNG_B64 = base64.b64encode(PNG_BYTES).decode("ascii")


def upload_sticker_rooms(mock_db, uid):
    """Two rooms with stickers for `uid`, plus another user's room.

    Returns the predictions' ids as strings: [older room, newer room, other user's].
    """
    result = mock_db.predictions.insert_many(
        [
            {
                "user_id": uid,
                "room_id": ROOM_A,
                "created_at": datetime(2026, 12, 1, 9, 30, tzinfo=timezone.utc),
                "items": [
                    {
                        "id": "s1",
                        "label": "chair",
                        "category": "seating",
                        "image": PNG_B64,
                    },
                    {"id": "s2", "label": "lamp", "image": PNG_B64, "deleted": True},
                    {"id": "s3", "label": "no picture", "image": None},
                ],
            },
            {
                "user_id": uid,
                "created_at": datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc),
                "items": [{"id": "s4", "label": "bed", "image": PNG_B64}],
            },
            {"user_id": "someone-else", "items": [{"id": "s9", "image": PNG_B64}]},
        ]
    )
    return [str(i) for i in result.inserted_ids]


def test_api_rooms_lists_rooms_without_images(client, mock_db):
    """/api/rooms lists all users' rooms (own first), with counts and photo URLs."""
    assert client.get("/api/rooms").status_code == 401

    other_uid = str(mock_db.users.insert_one({"username": "bob"}).inserted_id)
    client.post("/register", data={"username": "apirooms", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    older, newer, other = upload_sticker_rooms(mock_db, uid)
    mock_db.predictions.update_one(
        {"_id": mongomock.ObjectId(other)}, {"$set": {"user_id": other_uid}}
    )

    body = client.get("/api/rooms").get_json()
    assert [r["key"] for r in body["rooms"]] == [newer, older, other]
    newest, oldest, theirs = body["rooms"]
    assert newest["photo"] is None and newest["count"] == 1
    assert newest["owner_name"] == "My Room" and newest["is_mine"] is True
    assert oldest["photo"] == f"/rooms/{ROOM_A}/photo"
    assert oldest["count"] == 2  # s1 and s3; the deleted s2 isn't counted
    assert oldest["created_at"].startswith("2026-12-01T09:30")
    assert theirs["owner_name"] == "@bob" and theirs["is_mine"] is False
    assert PNG_B64 not in client.get("/api/rooms").get_data(as_text=True)


def test_api_room_stickers(client, mock_db):
    """Any room's visible stickers come with image URLs for logged-in users."""
    client.post("/register", data={"username": "apistick", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    older, _, other = upload_sticker_rooms(mock_db, uid)

    body = client.get(f"/api/rooms/{older}/stickers").get_json()
    # s2 is deleted and s3 has no image, so only s1 can be used
    assert body["stickers"] == [
        {
            "id": "s1",
            "label": "chair",
            "category": "seating",
            "image": "/stickers/s1.png",
        }
    ]
    other_body = client.get(f"/api/rooms/{other}/stickers").get_json()
    assert [s["id"] for s in other_body["stickers"]] == ["s9"]

    assert client.get("/api/rooms/not-an-id/stickers").status_code == 404
    client.post("/logout")
    assert client.get(f"/api/rooms/{older}/stickers").status_code == 401


def test_sticker_image_served_to_logged_in_users(client, mock_db):
    """Sticker PNGs are served as images, cached privately, and accessible across users."""
    client.post("/register", data={"username": "stickimg", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    upload_sticker_rooms(mock_db, uid)

    resp = client.get("/stickers/s4.png")
    assert resp.status_code == 200
    assert resp.data == PNG_BYTES
    assert resp.mimetype == "image/png"
    assert resp.headers["Cache-Control"] == "private, max-age=86400"

    # another user's non-deleted sticker is also accessible to logged-in users
    other_resp = client.get("/stickers/s9.png")
    assert other_resp.status_code == 200
    assert other_resp.data == PNG_BYTES

    for missing in ("s2", "s3", "nope"):  # deleted, no image, unknown
        assert client.get(f"/stickers/{missing}.png").status_code == 404
    client.post("/logout")
    assert client.get("/stickers/s4.png").status_code == 401
