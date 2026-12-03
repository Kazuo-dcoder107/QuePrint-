
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config
from ..database import get_db
from ..email_service import send_password_reset_email, send_verification_email
from ..models import EmailVerification, PasswordReset, User, utcnow
from ..schemas import (
    LoginIn,
    RegisterIn,
    ResendVerificationIn,
    VerifyEmailIn,
    PasswordResetRequestIn,
    PasswordResetConfirmIn,
)
from ..security import (
    create_token,
    current_user,
    hash_password,
    throttle_check,
    throttle_clear,
    throttle_fail,
    verify_password,
    throttle_clear_email,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

CODE_MINUTES = 10
RESEND_SECONDS = 60
MAX_CODE_ATTEMPTS = 5


def user_out(u: User):
    return {
        "id": u.id,
        "email": u.email,
        "full_name": u.full_name,
        "role": u.role,
    }


def generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_code(user_id: int, code: str) -> str:
    message = f"{user_id}:{code}".encode()
    return hmac.new(
        config.SECRET_KEY.encode(),
        message,
        hashlib.sha256,
    ).hexdigest()


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@router.post("/register", status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    """Create an inactive customer account and email a verification code."""
    email = str(data.email).lower()

    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists.")

    user = User(
        email=email,
        full_name=data.full_name.strip(),
        password_hash=hash_password(data.password),
        role="customer",
        is_active=False,
    )
    db.add(user)
    db.flush()

    now = utcnow()
    code = generate_code()

    verification = EmailVerification(
        user_id=user.id,
        code_hash=hash_code(user.id, code),
        expires_at=now + timedelta(minutes=CODE_MINUTES),
        attempts=0,
        last_sent_at=now,
    )
    db.add(verification)
    db.commit()

    send_verification_email(user.email, code)

    return {
        "message": "A verification code has been sent to your email.",
        "email": user.email,
    }


@router.post("/verify")
def verify_email(data: VerifyEmailIn, db: Session = Depends(get_db)):
    email = str(data.email).lower()

    user = db.scalar(select(User).where(User.email == email))
    if not user or user.role != "customer" or user.is_active:
        raise HTTPException(400, "Invalid or expired verification request.")

    verification = db.scalar(
        select(EmailVerification).where(
            EmailVerification.user_id == user.id
        )
    )
    if not verification:
        raise HTTPException(400, "Invalid or expired verification request.")

    if as_utc(verification.expires_at) <= utcnow():
        raise HTTPException(400, "Verification code expired. Request a new one.")

    if verification.attempts >= MAX_CODE_ATTEMPTS:
        raise HTTPException(429, "Too many incorrect codes. Request a new code.")

    expected = hash_code(user.id, data.code)
    if not hmac.compare_digest(verification.code_hash, expected):
        verification.attempts += 1
        db.commit()
        raise HTTPException(400, "Incorrect verification code.")

    user.is_active = True
    db.delete(verification)
    db.commit()

    return {
        "token": create_token(user),
        "user": user_out(user),
    }


@router.post("/resend-verification")
def resend_verification(
    data: ResendVerificationIn,
    db: Session = Depends(get_db),
):
    email = str(data.email).lower()
    user = db.scalar(select(User).where(User.email == email))

    # Avoid revealing whether an account exists or is already verified.
    if not user or user.role != "customer" or user.is_active:
        return {
            "message": "If your account needs verification, a new code will be sent."
        }

    verification = db.scalar(
        select(EmailVerification).where(
            EmailVerification.user_id == user.id
        )
    )
    if not verification:
        return {
            "message": "If your account needs verification, a new code will be sent."
        }

    now = utcnow()
    elapsed = (now - as_utc(verification.last_sent_at)).total_seconds()

    if elapsed < RESEND_SECONDS:
        wait = RESEND_SECONDS - int(elapsed)
        raise HTTPException(
            429,
            f"Please wait {wait} seconds before requesting another code.",
        )

    code = generate_code()
    verification.code_hash = hash_code(user.id, code)
    verification.expires_at = now + timedelta(minutes=CODE_MINUTES)
    verification.attempts = 0
    verification.last_sent_at = now
    db.commit()

    send_verification_email(user.email, code)

    return {"message": "A new verification code has been sent."}


@router.post("/login")
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    """Sign in with registered credentials (customers, staff and admins)."""
    email = str(data.email).lower()
    key = f"{email}|{request.client.host if request.client else ''}"
    throttle_check(key)

    user = db.scalar(select(User).where(User.email == email))
    if not user or not user.is_active or not verify_password(
        data.password, user.password_hash
    ):
        throttle_fail(key)
        raise HTTPException(401, "Incorrect email or password.")

    throttle_clear(key)

    is_staff = user.role in ("staff", "admin")
    if data.portal == "staff" and not is_staff:
        raise HTTPException(
            403,
            "This sign-in is for shop staff. Customers sign in on the main page.",
        )
    if data.portal == "customer" and is_staff:
        raise HTTPException(
            403,
            "This sign-in is for customers. Staff sign in on the Staff portal.",
        )

    return {"token": create_token(user), "user": user_out(user)}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


@router.post("/password-reset/request")
def request_password_reset(
    data: PasswordResetRequestIn,
    db: Session = Depends(get_db),
):
    """Send a one-time reset code to any active QuePrint account without disclosing whether it exists."""
    email = str(data.email).lower()
    user = db.scalar(
        select(User).where(
            User.email == email,
            User.is_active.is_(True),
        )
    )
    generic = {
        "message": "If an active QuePrint account exists for that email, a password reset code will be sent."
    }
    if not user:
        return generic

    reset = db.scalar(
        select(PasswordReset).where(PasswordReset.user_id == user.id)
    )
    now = utcnow()
    if reset:
        elapsed = (now - as_utc(reset.last_sent_at)).total_seconds()
        if elapsed < RESEND_SECONDS:
            return generic
    else:
        reset = PasswordReset(user_id=user.id)
        db.add(reset)

    code = generate_code()
    reset.code_hash = hash_code(user.id, code)
    reset.expires_at = now + timedelta(minutes=CODE_MINUTES)
    reset.attempts = 0
    reset.last_sent_at = now

    # Send before committing the new code. If SMTP fails, rollback so the
    # customer/admin is not locked out by a reset-code cooldown for an email
    # that was never delivered.
    try:
        send_password_reset_email(user.email, code)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    return generic


@router.post("/password-reset/confirm")
def confirm_password_reset(
    data: PasswordResetConfirmIn,
    db: Session = Depends(get_db),
):
    email = str(data.email).lower()
    user = db.scalar(
        select(User).where(
            User.email == email,
            User.is_active.is_(True),
        )
    )
    if not user:
        raise HTTPException(400, "Invalid or expired password reset code.")

    reset = db.scalar(
        select(PasswordReset).where(PasswordReset.user_id == user.id)
    )
    if not reset or as_utc(reset.expires_at) <= utcnow():
        raise HTTPException(400, "Invalid or expired password reset code.")
    if reset.attempts >= MAX_CODE_ATTEMPTS:
        raise HTTPException(429, "Too many incorrect codes. Request a new reset code.")

    expected = hash_code(user.id, data.code)
    if not hmac.compare_digest(reset.code_hash, expected):
        reset.attempts += 1
        db.commit()
        raise HTTPException(400, "Invalid or expired password reset code.")

    user.password_hash = hash_password(data.new_password)
    db.delete(reset)
    db.commit()
    throttle_clear_email(email)
    return {"message": "Your password has been reset. You can now sign in."}
