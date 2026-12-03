import logging
import smtplib
from email.message import EmailMessage

from fastapi import HTTPException

from . import config

logger = logging.getLogger("queprint.email")


def _send_email(to_email: str, subject: str, body: str):
    missing = [
        name for name, value in (
            ("SMTP_USERNAME", config.SMTP_USERNAME),
            ("SMTP_PASSWORD", config.SMTP_PASSWORD),
            ("SMTP_FROM_EMAIL", config.SMTP_FROM_EMAIL),
        ) if not value
    ]
    if missing:
        logger.error("SMTP is not configured; missing environment variables: %s", ", ".join(missing))
        raise HTTPException(
            503,
            "Email verification is temporarily unavailable. Please try again later.",
        )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config.SMTP_FROM_EMAIL
    message["To"] = to_email
    message.set_content(body)

    try:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as server:
            server.ehlo()
            if config.SMTP_USE_TLS:
                server.starttls()
                server.ehlo()
            server.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
            server.send_message(message)
    except smtplib.SMTPAuthenticationError:
        logger.exception(
            "SMTP authentication failed (host=%s port=%s username=%s). "
            "Check the Gmail address and App Password configured in the hosting environment.",
            config.SMTP_HOST, config.SMTP_PORT, config.SMTP_USERNAME,
        )
        raise HTTPException(
            503,
            "Email delivery is temporarily unavailable. The email provider rejected the configured credentials.",
        )
    except smtplib.SMTPRecipientsRefused:
        logger.exception("SMTP provider refused the recipient address.")
        raise HTTPException(503, "Email delivery was refused by the email provider.")
    except (OSError, smtplib.SMTPException):
        logger.exception(
            "SMTP delivery failed (host=%s port=%s tls=%s username=%s).",
            config.SMTP_HOST, config.SMTP_PORT, config.SMTP_USE_TLS, config.SMTP_USERNAME,
        )
        raise HTTPException(
            503,
            "We could not send your email. Please check the email service configuration and try again.",
        )

def send_verification_email(to_email: str, code: str):
    _send_email(
        to_email,
        "Your QuePrint verification code",
        f"""Hello,\n\nYour QuePrint verification code is:\n\n{code}\n\nThis code expires in 10 minutes.\n\nIf you did not create a QuePrint account, you can ignore this email.\n\nQuePrint\n""",
    )


def send_password_reset_email(to_email: str, code: str):
    _send_email(
        to_email,
        "Reset your QuePrint password",
        f"""Hello,\n\nYour QuePrint password reset code is:\n\n{code}\n\nThis code expires in 10 minutes and can only be used once.\n\nIf you did not request a password reset, you can ignore this email. Your password will remain unchanged.\n\nQuePrint\n""",
    )
