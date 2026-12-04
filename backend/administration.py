from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status
from psycopg.errors import LockNotAvailable
from pydantic import BaseModel, ConfigDict, EmailStr

from .auth import Session, csrf_security
from .db import Database
from .organizations import (
    ADMIN_ROLES,
    OWNER_ROLES,
    OrganizationCreate,
    Role,
    TenantDenied,
    organization_access,
)
from .pagination import Page, PageLimit, PageOffset

router = APIRouter(prefix="/organizations/{organization_id}", tags=["Organization administration"])


class OrganizationSettings(BaseModel):
    id: UUID
    name: str


class SettingsUpdate(OrganizationCreate):
    model_config = ConfigDict(extra="forbid")


class MemberRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["admin", "member"]


class Member(BaseModel):
    user_id: UUID
    email: EmailStr
    role: Role
    created_at: datetime


class AuditEvent(BaseModel):
    id: UUID
    actor_user_id: UUID | None
    action: str
    outcome: Literal["allowed", "denied"]
    reason_code: str
    request_id: UUID
    created_at: datetime


def lock_manageable_member(
    db: Database, session: Session, organization_id: UUID, user_id: UUID, action: str
) -> None:
    if user_id == session.user_id:
        raise TenantDenied(session, action, "owner_immutable", 403)
    target = db.execute(
        "SELECT user_id FROM memberships WHERE organization_id = %s AND user_id = %s FOR UPDATE",
        (organization_id, user_id),
    ).fetchone()
    if target is None:
        raise TenantDenied(session, action, "member_unavailable")


@router.get("/settings", response_model=OrganizationSettings)
def get_settings(organization_id: UUID, request: Request, db: Database):
    with organization_access(request, db, organization_id, "settings.read"):
        return db.execute("SELECT id, name FROM organizations WHERE id = %s", (organization_id,)).fetchone()


@router.patch("/settings", response_model=OrganizationSettings, dependencies=[csrf_security])
def update_settings(organization_id: UUID, payload: SettingsUpdate, request: Request, db: Database):
    with organization_access(request, db, organization_id, "settings.update", roles=OWNER_ROLES, write=True):
        return db.execute(
            "UPDATE organizations SET name = %s WHERE id = %s RETURNING id, name",
            (payload.name, organization_id),
        ).fetchone()


@router.get("/members", response_model=list[Member])
def list_members(organization_id: UUID, request: Request, db: Database):
    with organization_access(request, db, organization_id, "member.list"):
        return db.execute(
            """
            SELECT m.user_id, u.email, m.role, m.created_at
            FROM memberships m JOIN users u ON u.id = m.user_id
            WHERE m.organization_id = %s ORDER BY u.email, m.user_id
            """,
            (organization_id,),
        ).fetchall()


@router.patch("/members/{user_id}", response_model=Member, dependencies=[csrf_security])
def update_member(organization_id: UUID, user_id: UUID, payload: MemberRoleUpdate, request: Request, db: Database):
    action = "member.update"
    with organization_access(request, db, organization_id, action, roles=OWNER_ROLES, write=True) as session:
        lock_manageable_member(db, session, organization_id, user_id, action)
        return db.execute(
            """
            UPDATE memberships m SET role = %s FROM users u
            WHERE m.organization_id = %s AND m.user_id = %s AND u.id = m.user_id
            RETURNING m.user_id, u.email, m.role, m.created_at
            """,
            (payload.role, organization_id, user_id),
        ).fetchone()


@router.delete("/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[csrf_security])
def remove_member(organization_id: UUID, user_id: UUID, request: Request, db: Database):
    action = "member.remove"
    try:
        with organization_access(request, db, organization_id, action, roles=OWNER_ROLES, write=True) as session:
            lock_manageable_member(db, session, organization_id, user_id, action)
            # A concurrent request can hold a session lock while waiting for this membership.
            # Fail without waiting for that session so the transaction can roll back immediately.
            db.execute(
                "SELECT id FROM sessions WHERE active_organization_id = %s AND user_id = %s FOR UPDATE NOWAIT",
                (organization_id, user_id),
            )
            db.execute(
                "UPDATE sessions SET active_organization_id = NULL WHERE active_organization_id = %s AND user_id = %s",
                (organization_id, user_id),
            )
            db.execute("DELETE FROM memberships WHERE organization_id = %s AND user_id = %s", (organization_id, user_id))
    except LockNotAvailable:
        raise HTTPException(409, "Membership is busy. Retry removal.") from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/audit-events", response_model=Page[AuditEvent])
def list_audit_events(
    organization_id: UUID, request: Request, db: Database, limit: PageLimit = 25, offset: PageOffset = 0,
):
    with organization_access(request, db, organization_id, "audit.list", roles=ADMIN_ROLES):
        return db.execute(
            """
            WITH scoped AS NOT MATERIALIZED (
                SELECT id, actor_user_id, action, outcome, reason_code, request_id, created_at
                FROM audit_events WHERE organization_id = %s
            ), page AS (SELECT * FROM scoped ORDER BY created_at DESC, id LIMIT %s OFFSET %s)
            SELECT (SELECT count(*) FROM scoped) AS total,
                   coalesce(jsonb_agg(to_jsonb(page) ORDER BY created_at DESC, id), '[]') AS items
            FROM page
            """,
            (organization_id, limit, offset),
        ).fetchone()
