"""Unit tests for stickers.py (sticker API and sticker images)."""

# pylint: disable=duplicate-code

import base64
from datetime import datetime, timezone

import mongomock

from test_webapp import (  # pylint: disable=unused-import
    ROOM_A,
    fixture_client,
    fixture_mock_db,
)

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
