"""Unit tests for gallery.py (gallery, room and decorate pages, deleting stickers)."""

from datetime import datetime, timezone

from test_webapp import (  # pylint: disable=unused-import
    ROOM_A,
    fixture_client,
    fixture_mock_db,
)

import gallery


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


def test_decorate_page_only_for_own_rooms_with_photos(client, mock_db):
    """Users can only decorate their own rooms that have a stored photo."""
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

    # The user can decorate their own room.
    page = client.get(f"/gallery/rooms/{dec1}/decorate")
    assert page.status_code == 200

    html = page.get_data(as_text=True)
    assert f'data-photo="/rooms/{ROOM_A}/photo"' in html
    assert f'data-room-key="{dec1}"' in html
    assert 'id="decorate-canvas"' in html
    assert "js/decorate.js" in html and "css/decorate.css" in html
    assert f'href="/gallery/rooms/{dec1}"' in html

    # The user's own room page displays the decorate link.
    assert f"/gallery/rooms/{dec1}/decorate" in client.get(
        f"/gallery/rooms/{dec1}"
    ).get_data(as_text=True)

    # The user cannot decorate another user's room.
    pub_decorate = client.get(f"/gallery/rooms/{other_with_photo}/decorate")
    assert pub_decorate.status_code == 403

    # Another user's public room remains viewable without the decorate link.
    public_page = client.get(f"/gallery/public/{other_with_photo}")
    assert public_page.status_code == 200
    assert f"/gallery/rooms/{other_with_photo}/decorate" not in public_page.get_data(
        as_text=True
    )

    # The user's own public room displays the decorate link.
    own_public_page = client.get(f"/gallery/public/{dec1}")
    assert own_public_page.status_code == 200
    assert f"/gallery/rooms/{dec1}/decorate" in own_public_page.get_data(as_text=True)

    # Rooms without photos and invalid room IDs return 404.
    assert client.get(f"/gallery/rooms/{dec2}/decorate").status_code == 404
    assert client.get("/gallery/rooms/not-an-id/decorate").status_code == 404

    # Logged-out users are redirected to login.
    client.post("/logout")
    logged_out = client.get(f"/gallery/rooms/{dec1}/decorate")
    assert logged_out.status_code == 302
    assert "/login" in logged_out.headers["Location"]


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


def test_public_gallery_requires_login(client):
    """Logged-out users are redirected to login from the public gallery."""
    response = client.get("/gallery/public")

    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_public_gallery_shows_all_rooms(client, mock_db):
    """The public gallery includes rooms belonging to multiple users."""
    client.post("/register", data={"username": "publicuser", "password": "pw"})

    with client.session_transaction() as sess:
        uid = sess["user_id"]

    dec1, dec2, _, other = upload_rooms(mock_db, uid)

    rooms = gallery.get_public_rooms()
    room_ids = [room["id"] for room in rooms]

    assert dec1 in room_ids
    assert dec2 in room_ids
    assert other in room_ids
    assert any(room["owner_name"] == "publicuser" for room in rooms)

    response = client.get("/gallery/public")
    assert response.status_code == 200


def test_public_gallery_hides_own_rooms(client, mock_db):
    """Users don't see their own rooms in the public gallery, only other users'."""
    client.post("/register", data={"username": "hideme", "password": "pw"})
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    dec1, dec2, _, other = upload_rooms(mock_db, uid)

    room_ids = [room["id"] for room in gallery.get_public_rooms(exclude_user_id=uid)]
    assert room_ids == [other]

    page = client.get("/gallery/public").get_data(as_text=True)
    assert f"/gallery/public/{other}" in page
    assert f"/gallery/public/{dec1}" not in page
    assert f"/gallery/public/{dec2}" not in page
