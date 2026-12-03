import smtplib
from email.message import EmailMessage

from fastapi import HTTPException

from . import config


def _send_email(to_email: str, subject: str, body: str):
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
    message["Subject"] = subject
    message["From"] = config.SMTP_FROM_EMAIL
    message["To"] = to_email
    message.set_content(body)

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
