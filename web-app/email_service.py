"""Password reset token generation and SMTP delivery."""

from email.message import EmailMessage
import os
import smtplib

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

RESET_SALT = "password-reset"


def generate_reset_token(email: str) -> str:
    """Create a signed, URL-safe password reset token."""
    serializer = URLSafeTimedSerializer(current_app.secret_key)
    return serializer.dumps(email, salt=RESET_SALT)


def verify_reset_token(token: str, max_age: int = 3600) -> str | None:
    """Return the email inside a valid token, or None if invalid/expired."""
    serializer = URLSafeTimedSerializer(current_app.secret_key)
    try:
        return serializer.loads(token, salt=RESET_SALT, max_age=max_age)
    except (SignatureExpired, BadSignature):
        return None


def send_reset_email(to_email: str, reset_url: str) -> None:
    """Send a password reset link via SMTP, or log it when SMTP is unconfigured."""
    mail_user = os.getenv("MAIL_USERNAME")
    mail_pass = os.getenv("MAIL_PASSWORD")
    mail_server = os.getenv("MAIL_SERVER", "smtp.gmail.com")
    mail_port = int(os.getenv("MAIL_PORT", "587"))

    if not mail_user or not mail_pass:
        current_app.logger.info("Password reset link for %s: %s", to_email, reset_url)
        return

    msg = EmailMessage()
    msg["Subject"] = "Password Reset Request"
    msg["From"] = mail_user
    msg["To"] = to_email
    msg.set_content(
        f"Click the link below to reset your password (expires in 1 hour):\n\n{reset_url}"
    )

    with smtplib.SMTP(mail_server, mail_port, timeout=10) as smtp:
        smtp.starttls()
        smtp.login(mail_user, mail_pass)
        smtp.send_message(msg)
