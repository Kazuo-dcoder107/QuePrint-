import smtplib
from email.message import EmailMessage

from fastapi import HTTPException

from . import config


def send_verification_email(to_email: str, code: str):
    if not all([
        config.SMTP_USERNAME,
        config.SMTP_PASSWORD,
        config.SMTP_FROM_EMAIL,
    ]):
        raise HTTPException(
            503,
            "Email verification is temporarily unavailable. Please try again later.",
        )

    message = EmailMessage()
    message["Subject"] = "Your QuePrint verification code"
    message["From"] = config.SMTP_FROM_EMAIL
    message["To"] = to_email
    message.set_content(
        f"""Hello,

Your QuePrint verification code is:

{code}

This code expires in 10 minutes.

If you did not create a QuePrint account, you can ignore this email.

QuePrint
"""
    )

    try:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as server:
            if config.SMTP_USE_TLS:
                server.starttls()
            server.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
            server.send_message(message)
    except (OSError, smtplib.SMTPException):
        raise HTTPException(
            503,
            "We could not send your verification email. Please try again later.",
        )