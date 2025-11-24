import secrets
import uuid
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from genevault.models import Invite, Session, User

SESSION_COOKIE = "genevault_session"
SESSION_TTL_HOURS = 24
INVITE_TTL_DAYS = 7


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))


async def create_session(user_id: str, db: AsyncSession) -> str:
    token = secrets.token_urlsafe(48)
    now = datetime.now(timezone.utc)
    session = Session(
        id=token,
        user_id=user_id,
        created_at=now,
        expires_at=now + timedelta(hours=SESSION_TTL_HOURS),
    )
    db.add(session)
    await db.commit()
    return token


async def get_current_user(request: Request, db: AsyncSession) -> User | None:
    from genevault.config import settings

    # When auth is disabled, return the admin user directly
    if not settings.AUTH_ENABLED:
        result = await db.execute(select(User).where(User.is_admin.is_(True)).limit(1))
        admin = result.scalar_one_or_none()
        return admin

    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None

    result = await db.execute(
        select(Session).where(Session.id == token)
    )
    session = result.scalar_one_or_none()
    if session is None:
        return None

    now = datetime.now(timezone.utc)
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < now:
        await db.delete(session)
        await db.commit()
        return None

    result = await db.execute(
        select(User).where(User.id == session.user_id)
    )
    return result.scalar_one_or_none()


async def require_auth(request: Request, db: AsyncSession) -> User:
    user = await get_current_user(request, db)
    if user is None:
        raise _redirect_login()
    return user


async def require_admin(request: Request, db: AsyncSession) -> User:
    user = await require_auth(request, db)
    if not user.is_admin:
        raise _redirect_login()
    return user


def _redirect_login():
    from fastapi import HTTPException

    response = RedirectResponse(url="/login", status_code=303)
    raise HTTPException(status_code=303, detail="Not authenticated", headers=dict(response.headers))


async def create_invite(admin_user_id: str, email: str | None, db: AsyncSession) -> str:
    token = str(uuid.uuid4())
    now = datetime.now(timezone.utc)
    invite = Invite(
        id=token,
        created_by=admin_user_id,
        email=email if email else None,
        expires_at=now + timedelta(days=INVITE_TTL_DAYS),
        created_at=now,
    )
    db.add(invite)
    await db.commit()
    return token


async def validate_invite(token: str, db: AsyncSession) -> Invite | None:
    result = await db.execute(
        select(Invite).where(Invite.id == token)
    )
    invite = result.scalar_one_or_none()
    if invite is None:
        return None

    if invite.used_by is not None:
        return None

    now = datetime.now(timezone.utc)
    expires = invite.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires < now:
        return None

    return invite
