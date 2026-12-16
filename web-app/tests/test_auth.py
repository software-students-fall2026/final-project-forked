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
