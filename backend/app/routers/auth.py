from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.auth import (
    RateLimiter,
    end_session,
    find_user_by_email,
    hash_password,
    hash_recovery_code,
    new_recovery_code,
    start_session,
    verify_password,
)
from app.config import CONSENT_VERSION
from app.db import get_db
from app.orm import ConsentRecord, User
from app.routers.account import me_dict
from app.schemas import AnonymousIn, LoginIn, RegisterIn

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _limiter(request: Request) -> RateLimiter:
    return request.app.state.login_limiter


def _check_onboarding(body: AnonymousIn | RegisterIn) -> None:
    if not body.age_confirmed:
        raise HTTPException(400, "MindGuard is for adults (18+) in this version.")
    if body.consent_version != CONSENT_VERSION:
        raise HTTPException(400, "Please review and accept the current privacy notice.")


def _create_user(db: Session, body: AnonymousIn | RegisterIn, **fields) -> User:
    now = datetime.now(timezone.utc)
    user = User(
        age_confirmed_at=now,
        timezone=body.timezone or "Asia/Kolkata",
        country=body.country or "IN",
        llm_opt_in=body.llm_consent,
        created_at=now,
        **fields,
    )
    db.add(user)
    db.flush()
    purposes = ["core"] + (["llm"] if body.llm_consent else [])
    db.add(ConsentRecord(user_id=user.id, version=body.consent_version, purposes=purposes, granted_at=now))
    return user


@router.post("/register", status_code=201)
def register(body: RegisterIn, response: Response, db: Session = Depends(get_db)):
    _check_onboarding(body)
    if find_user_by_email(db, body.email):
        raise HTTPException(409, "An account with this email already exists.")
    user = _create_user(db, body, email=body.email, password_hash=hash_password(body.password), display_name=body.display_name)
    db.commit()
    start_session(db, user, response)
    return {"user": me_dict(db, user)}


@router.post("/anonymous", status_code=201)
def anonymous(body: AnonymousIn, response: Response, db: Session = Depends(get_db)):
    _check_onboarding(body)
    code = new_recovery_code()
    user = _create_user(db, body, recovery_code_hash=hash_recovery_code(code))
    db.commit()
    start_session(db, user, response)
    return {"user": me_dict(db, user), "recovery_code": code}


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    key = f"login:{request.client.host if request.client else 'unknown'}"
    limiter = _limiter(request)
    limiter.check(key)
    user: User | None = None
    if body.recovery_code:
        from sqlalchemy import select

        user = db.scalar(select(User).where(User.recovery_code_hash == hash_recovery_code(body.recovery_code)))
    elif body.email and body.password:
        candidate = find_user_by_email(db, body.email)
        if candidate and verify_password(body.password, candidate.password_hash):
            user = candidate
    if user is None:
        limiter.fail(key)
        raise HTTPException(401, "Those details didn't match an account.")
    limiter.reset(key)
    start_session(db, user, response)
    return {"user": me_dict(db, user)}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    end_session(db, request, response)
    return {"ok": True}
