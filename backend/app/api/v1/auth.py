import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import ACCESS_COOKIE, CSRF_COOKIE, get_current_user, get_optional_user
from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, hash_password, hash_token, new_opaque_token, verify_password
from app.models import User, UserPreferences, UserToken
from app.schemas import AuthOut, ForgotPasswordIn, LoginIn, Message, RegisterIn, ResetPasswordIn, UserOut, VerifyEmailIn
from app.services.mailer import send_email

router = APIRouter(prefix="/auth", tags=["auth"])
auth_limit = Depends(rate_limiter("auth", settings.RATE_LIMIT_AUTH_PER_MINUTE))


def user_out(u: User) -> UserOut:
    return UserOut(
        id=u.id, name=u.name, email=u.email, role=u.role, profile_image=u.profile_image,
        email_verified=u.email_verified_at is not None, created_at=u.created_at,
    )


def _set_session(response: Response, user: User) -> str:
    token = create_access_token(user.id, user.role, user.token_version)
    max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    secure = settings.is_production
    response.set_cookie(ACCESS_COOKIE, token, max_age=max_age, httponly=True, secure=secure, samesite="lax", path="/")
    response.set_cookie(CSRF_COOKIE, secrets.token_urlsafe(24), max_age=max_age, httponly=False, secure=secure, samesite="lax", path="/")
    return token


async def _issue_token(db: AsyncSession, user: User, purpose: str, ttl: timedelta) -> str:
    raw, digest = new_opaque_token()
    db.add(UserToken(user_id=user.id, purpose=purpose, token_hash=digest, expires_at=datetime.now(UTC) + ttl))
    return raw


async def _consume_token(db: AsyncSession, raw: str, purpose: str) -> User:
    tok = (
        await db.execute(select(UserToken).where(UserToken.token_hash == hash_token(raw), UserToken.purpose == purpose))
    ).scalar_one_or_none()
    if tok is None or tok.used_at is not None or tok.expires_at < datetime.now(UTC):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This link is invalid or has expired")
    tok.used_at = datetime.now(UTC)
    user = await db.get(User, tok.user_id)
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This link is invalid or has expired")
    return user


@router.post("/register", response_model=AuthOut, status_code=201, dependencies=[auth_limit])
async def register(body: RegisterIn, response: Response, db: AsyncSession = Depends(get_db)):
    email = body.email.lower()
    if (await db.execute(select(User.id).where(func.lower(User.email) == email))).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(name=body.name.strip(), email=email, password_hash=hash_password(body.password), role="user", token_version=0)
    db.add(user)
    await db.flush()
    db.add(UserPreferences(user_id=user.id))
    raw = await _issue_token(db, user, "verify_email", timedelta(days=2))
    await db.commit()
    await db.refresh(user)
    await send_email(
        user.email, "Verify your NewsMind AI email",
        f"Hi {user.name},\n\nConfirm your email address: {settings.FRONTEND_URL}/verify-email?token={raw}\n",
    )
    return AuthOut(user=user_out(user), access_token=_set_session(response, user))


@router.post("/login", response_model=AuthOut, dependencies=[auth_limit])
async def login(body: LoginIn, response: Response, db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(func.lower(User.email) == body.email.lower()))).scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash) or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    return AuthOut(user=user_out(user), access_token=_set_session(response, user))


@router.post("/logout", response_model=Message)
async def logout(response: Response, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    # Bumping the token version revokes every token issued so far for this user.
    await db.execute(update(User).where(User.id == user.id).values(token_version=User.token_version + 1))
    await db.commit()
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")
    return Message(message="Logged out")


@router.post("/forgot-password", response_model=Message, dependencies=[auth_limit])
async def forgot_password(body: ForgotPasswordIn, db: AsyncSession = Depends(get_db)):
    user = (await db.execute(select(User).where(func.lower(User.email) == body.email.lower()))).scalar_one_or_none()
    if user and user.is_active:
        raw = await _issue_token(db, user, "reset_password", timedelta(hours=1))
        await db.commit()
        await send_email(
            user.email, "Reset your NewsMind AI password",
            f"Reset your password (valid for 1 hour): {settings.FRONTEND_URL}/reset-password?token={raw}\n"
            "If you did not request this, ignore this email.",
        )
    # Same response whether or not the account exists, to avoid leaking registered emails.
    return Message(message="If an account exists for that email, a reset link has been sent.")


@router.post("/reset-password", response_model=Message, dependencies=[auth_limit])
async def reset_password(body: ResetPasswordIn, db: AsyncSession = Depends(get_db)):
    user = await _consume_token(db, body.token, "reset_password")
    user.password_hash = hash_password(body.password)
    user.token_version += 1
    await db.commit()
    return Message(message="Password updated. Please sign in.")


@router.post("/verify-email", response_model=Message, dependencies=[auth_limit])
async def verify_email(body: VerifyEmailIn, db: AsyncSession = Depends(get_db)):
    user = await _consume_token(db, body.token, "verify_email")
    user.email_verified_at = user.email_verified_at or datetime.now(UTC)
    await db.commit()
    return Message(message="Email verified")


@router.post("/resend-verification", response_model=Message, dependencies=[auth_limit])
async def resend_verification(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if user.email_verified_at:
        return Message(message="Email already verified")
    raw = await _issue_token(db, user, "verify_email", timedelta(days=2))
    await db.commit()
    await send_email(user.email, "Verify your NewsMind AI email", f"Confirm your email: {settings.FRONTEND_URL}/verify-email?token={raw}\n")
    return Message(message="Verification email sent")


@router.get("/session")
async def session(user: User | None = Depends(get_optional_user)):
    """Like /me but returns {"user": null} instead of 401 for anonymous visitors."""
    return {"user": user_out(user) if user else None}


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user_out(user)
