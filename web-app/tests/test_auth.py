"""Unit tests for auth.py (register, login, logout, password recovery)."""

from test_webapp import fixture_client, fixture_mock_db  # pylint: disable=unused-import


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
