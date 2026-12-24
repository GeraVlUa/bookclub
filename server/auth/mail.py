"""Sending verification and password-reset emails over SMTP."""

from email.message import EmailMessage

import aiosmtplib

from server.config import Settings


class EmailNotConfigured(RuntimeError):
    """SMTP settings are missing; callers translate this into a 503 without leaking details."""


async def send_mail(settings: Settings, *, to: str, subject: str, body: str) -> None:
    if not settings.smtp_host or not settings.smtp_from:
        raise EmailNotConfigured("SMTP_HOST and SMTP_FROM must be set to send email")
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    password = (
        settings.smtp_password.get_secret_value()
        if settings.smtp_password is not None
        else None
    )
    await aiosmtplib.send(
        message,
        hostname=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_username or None,
        password=password,
        start_tls=settings.smtp_start_tls,
        use_tls=settings.smtp_ssl,
        timeout=15,
    )
