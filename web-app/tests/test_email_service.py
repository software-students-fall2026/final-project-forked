"""Unit tests for email_service.py (sending the password reset email)."""

from unittest.mock import MagicMock, patch

from email_service import send_reset_email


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
