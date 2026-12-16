"""Unit tests for user_profile.py (profile pages and user list)."""

# pylint: disable=duplicate-code

from test_webapp import (  # pylint: disable=unused-import
    fixture_client,
    fixture_mock_db,
)
import user_profile


def test_profile_pages(client, mock_db, monkeypatch):
    """Profiles show room/sticker counts; email only on your own; bad ids 404."""
    monkeypatch.setattr(user_profile, "get_db", lambda: mock_db)

    for path in ("/profile", "/users", "/users/anything"):
        assert client.get(path).status_code == 302  # logged out -> login

    bob_id = str(
        mock_db.users.insert_one(
            {"username": "bob", "email": "bob@example.com"}
        ).inserted_id
    )
    client.post(
        "/register",
        data={"username": "alice", "email": "alice@example.com", "password": "pw"},
    )
    with client.session_transaction() as sess:
        uid = sess["user_id"]
    mock_db.predictions.insert_many(
        [
            {"user_id": uid, "items": [{"id": "a"}, {"id": "b"}]},
            {"user_id": uid, "items": [{"id": "c", "deleted": True}]},  # empty room
            {"user_id": uid},  # no items at all
            {"user_id": bob_id, "items": [{"id": "d"}]},
        ]
    )

    mine = client.get("/profile").get_data(as_text=True)
    assert "My Profile" in mine and "alice@example.com" in mine
    assert "<strong>Rooms:</strong> 1" in mine
    assert "<strong>Stickers:</strong> 2" in mine

    theirs = client.get(f"/users/{bob_id}").get_data(as_text=True)
    assert "bob&#39;s Profile" in theirs
    assert "bob@example.com" not in theirs
    assert "<strong>Stickers:</strong> 1" in theirs

    users = client.get("/users").get_data(as_text=True)
    assert "alice" in users and "bob" in users

    assert client.get("/users/not-an-id").status_code == 404
    assert client.get("/users/656f0c0c0c0c0c0c0c0c0c0f").status_code == 404
