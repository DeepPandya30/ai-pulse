"""Email delivery. Uses SMTP when configured; otherwise logs the message (development)."""

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger(__name__)
# Tests inspect this to read verification/reset links.
OUTBOX: list[dict] = []


def _send_smtp(msg: EmailMessage) -> None:
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
        smtp.starttls()
        if settings.SMTP_USER:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(msg)


async def send_email(to: str, subject: str, body: str) -> None:
    OUTBOX.append({"to": to, "subject": subject, "body": body})
    del OUTBOX[:-50]
    if not settings.SMTP_HOST:
        if not settings.is_production:
            logger.info("email (not sent, SMTP not configured) to=%s subject=%s body=%s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.SMTP_FROM, to, subject
    msg.set_content(body)
    try:
        await asyncio.to_thread(_send_smtp, msg)
    except (OSError, smtplib.SMTPException):
        logger.exception("failed to send email to %s", to)
