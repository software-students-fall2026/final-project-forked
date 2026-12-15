"""Email queuing and optional SMTP delivery."""

from datetime import datetime, timezone
from email.message import EmailMessage
import os
import smtplib

from flask import current_app

from db import get_db


def send_and_log_email(
    to_email: str, subject: str, body: str, user_id: str | None = None
) -> str:
    """Store an email record in MongoDB and send via SMTP if configured."""
    mail_user = os.getenv("MAIL_USERNAME")
    mail_pass = os.getenv("MAIL_PASSWORD")
    mail_server = os.getenv("MAIL_SERVER", "smtp.gmail.com")
    mail_port = int(os.getenv("MAIL_PORT", "587"))

    status = "queued"
    if mail_user and mail_pass:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = mail_user
            msg["To"] = to_email
            msg.set_content(body)

            with smtplib.SMTP(mail_server, mail_port, timeout=10) as smtp:
                smtp.starttls()
                smtp.login(mail_user, mail_pass)
                smtp.send_message(msg)
            status = "sent"
        except smtplib.SMTPException:
            current_app.logger.exception("Failed to send email to %s", to_email)
            status = "failed"

    result = get_db().emails.insert_one(
        {
            "user_id": user_id,
            "to_email": to_email,
            "subject": subject,
            "body": body,
            "status": status,
            "created_at": datetime.now(timezone.utc),
        }
    )
    return str(result.inserted_id)
