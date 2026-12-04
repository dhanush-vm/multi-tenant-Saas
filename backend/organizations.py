from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request, status
from pydantic import BaseModel, StringConstraints

from .auth import Session, csrf_security, require_csrf, require_session
from .db import Database

router = APIRouter(tags=["Organizations"])
Role = Literal["owner", "admin", "member"]
MEMBER_ROLES = ("owner", "admin", "member")
ADMIN_ROLES = ("owner", "admin")
OWNER_ROLES = ("owner",)


class OrganizationCreate(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]*$")
    ]


class OrganizationMembership(BaseModel):
    id: UUID
    name: str
    role: Role


class OrganizationSelection(BaseModel):
    organization_id: UUID


class TenantDenied(Exception):
    def __init__(self, session: Session, action: str, reason: str, code: int = 404):
        self.session = session
        self.action = action
        self.reason = reason
        self.code = code


def require_organization_role(
    db: Database, session: Session, organization_id: UUID, action: str, roles: tuple[str, ...]
) -> None:
    if session.active_organization_id is None:
        raise TenantDenied(session, action, "no_active_organization", 403)
    if session.active_organization_id != organization_id:
        raise TenantDenied(session, action, "organization_mismatch")

    membership = db.execute(
        "SELECT role FROM memberships WHERE organization_id = %s AND user_id = %s FOR SHARE",
        (organization_id, session.user_id),
    ).fetchone()
    if membership is None or membership["role"] not in roles:
        raise TenantDenied(session, action, "insufficient_role", 403)


@contextmanager
def organization_access(
    request: Request, db: Database, organization_id: UUID, action: str,
    *, roles: tuple[str, ...] = MEMBER_ROLES, write: bool = False,
) -> Iterator[Session]:
    with db.transaction():
        session = require_session(request, db, lock=True)
        if write:
            require_csrf(request, session)
        require_organization_role(db, session, organization_id, action, roles)
        yield session


@router.get("/organizations", response_model=list[OrganizationMembership])
def list_organizations(request: Request, db: Database):
    session = require_session(request, db)
    return db.execute(
        """
        SELECT o.id, o.name, m.role FROM memberships m
        JOIN organizations o ON o.id = m.organization_id
        WHERE m.user_id = %s ORDER BY o.name, o.id
        """,
        (session.user_id,),
    ).fetchall()


@router.post(
    "/organizations", response_model=OrganizationMembership, status_code=status.HTTP_201_CREATED,
    dependencies=[csrf_security],
)
def create_organization(payload: OrganizationCreate, request: Request, db: Database):
    with db.transaction():
        session = require_session(request, db, lock=True)
        require_csrf(request, session)
        organization = db.execute(
            "INSERT INTO organizations (name) VALUES (%s) RETURNING id, name", (payload.name,)
        ).fetchone()
        db.execute(
            "INSERT INTO memberships (organization_id, user_id, role) VALUES (%s, %s, 'owner')",
            (organization["id"], session.user_id),
        )
    return {**organization, "role": "owner"}


@router.post("/session/organization", response_model=OrganizationMembership, dependencies=[csrf_security])
def select_organization(payload: OrganizationSelection, request: Request, db: Database):
    with db.transaction():
        session = require_session(request, db, lock=True)
        require_csrf(request, session)
        organization = db.execute(
            """
            SELECT o.id, o.name, m.role FROM memberships m
            JOIN organizations o ON o.id = m.organization_id
            WHERE m.user_id = %s AND m.organization_id = %s FOR SHARE OF m
            """,
            (session.user_id, payload.organization_id),
        ).fetchone()
        if organization is None:
            raise TenantDenied(session, "organization.select", "organization_unavailable")
        db.execute(
            "UPDATE sessions SET active_organization_id = %s WHERE id = %s",
            (organization["id"], session.id),
        )
    return organization
