import hashlib
import hmac
import secrets
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response, Security, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, EmailStr, StringConstraints

from .db import Database

router = APIRouter(prefix="/auth", tags=["Authentication"])
COOKIE = "cloud05_session"
SESSION_SECONDS = 12 * 60 * 60
CSRF_HEADER = "X-CSRF-Token"
csrf_security = Security(APIKeyHeader(name=CSRF_HEADER, auto_error=False))
passwords = PasswordHasher()
dummy_password_hash = passwords.hash(secrets.token_urlsafe(32))


class Registration(BaseModel):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=12, max_length=128)]


class Credentials(BaseModel):
    email: EmailStr
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class Account(BaseModel):
    id: UUID
    email: EmailStr


class SessionInfo(BaseModel):
    user: Account
    active_organization_id: UUID | None
    csrf_token: str


@dataclass(frozen=True)
class Session:
    id: UUID
    user_id: UUID
    email: str
    active_organization_id: UUID | None
    csrf_token: str

    def info(self) -> SessionInfo:
        return SessionInfo(
            user=Account(id=self.user_id, email=self.email),
            active_organization_id=self.active_organization_id,
            csrf_token=self.csrf_token,
        )


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def csrf_token(token: str) -> str:
    return hmac.digest(token.encode(), b"cloud05 csrf", "sha256").hex()


def require_session(request: Request, db: Database, *, lock: bool = False) -> Session:
    raw_token = request.cookies.get(COOKIE)
    if not raw_token or len(raw_token) != 43:
        raise HTTPException(401, "Authentication required")

    query = """
        SELECT s.id, s.user_id, u.email, s.active_organization_id
        FROM sessions s JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = %s AND s.revoked_at IS NULL AND s.expires_at > clock_timestamp()
    """
    if lock:
        query += " FOR UPDATE OF s"
    row = db.execute(query, (token_hash(raw_token),)).fetchone()
    if row is None:
        raise HTTPException(401, "Authentication required")
    return Session(**row, csrf_token=csrf_token(raw_token))


def require_csrf(request: Request, session: Session) -> None:
    supplied = request.headers.get(CSRF_HEADER, "")
    if not hmac.compare_digest(supplied.encode(), session.csrf_token.encode()):
        raise HTTPException(403, "CSRF validation failed")


def require_json(request: Request) -> None:
    content_type = request.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(415, "Expected application/json")


@router.post("/register", status_code=status.HTTP_201_CREATED, response_model=Account)
def register(payload: Registration, request: Request, db: Database):
    require_json(request)
    row = db.execute(
        """
        INSERT INTO users (email, password_hash) VALUES (%s, %s)
        ON CONFLICT (email) DO NOTHING RETURNING id, email
        """,
        (payload.email.lower(), passwords.hash(payload.password)),
    ).fetchone()
    if row is None:
        raise HTTPException(409, "An account with this email already exists")
    return row


@router.post("/login", response_model=SessionInfo)
def login(payload: Credentials, request: Request, response: Response, db: Database):
    require_json(request)
    row = db.execute(
        "SELECT id, email, password_hash FROM users WHERE email = %s",
        (payload.email.lower(),),
    ).fetchone()
    try:
        passwords.verify(row["password_hash"] if row else dummy_password_hash, payload.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Invalid credentials") from None
    if row is None:
        raise HTTPException(401, "Invalid credentials")

    raw_token = secrets.token_urlsafe(32)
    with db.transaction():
        previous_token = request.cookies.get(COOKIE)
        if previous_token and len(previous_token) == 43:
            db.execute(
                "UPDATE sessions SET revoked_at = now() WHERE token_hash = %s AND revoked_at IS NULL",
                (token_hash(previous_token),),
            )
        db.execute(
            """
            INSERT INTO sessions (user_id, token_hash, expires_at)
            VALUES (%s, %s, now() + make_interval(secs => %s))
            """,
            (row["id"], token_hash(raw_token), SESSION_SECONDS),
        )
    response.set_cookie(
        COOKIE,
        raw_token,
        max_age=SESSION_SECONDS,
        secure=request.app.state.settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )
    return SessionInfo(
        user=Account(id=row["id"], email=row["email"]),
        active_organization_id=None,
        csrf_token=csrf_token(raw_token),
    )


@router.get("/session", response_model=SessionInfo)
def get_session(request: Request, db: Database):
    return require_session(request, db).info()


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, dependencies=[csrf_security])
def logout(request: Request, db: Database):
    with db.transaction():
        session = require_session(request, db, lock=True)
        require_csrf(request, session)
        db.execute("UPDATE sessions SET revoked_at = now() WHERE id = %s", (session.id,))
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(COOKIE, secure=request.app.state.settings.secure_cookies, httponly=True, samesite="lax")
    return response
