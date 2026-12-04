import logging
import secrets
import smtplib
from datetime import datetime
from email.message import EmailMessage
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, StringConstraints

from .auth import csrf_security, require_csrf, require_session, token_hash
from .db import Database
from .organizations import ADMIN_ROLES, OrganizationMembership, TenantDenied, organization_access
from .settings import Settings

router = APIRouter(tags=["Invitations"])
logger = logging.getLogger(__name__)
INVITATIONS_PATH = "/organizations/{organization_id}/invitations"


class InvitationCreate(BaseModel):
    email: EmailStr


class InvitationAccept(BaseModel):
    token: Annotated[str, StringConstraints(min_length=43, max_length=43)]


class Invitation(BaseModel):
    id: UUID
    email: EmailStr
    created_at: datetime
    expires_at: datetime


class SentInvitation(Invitation):
    email_sent: bool


def send_invitation(settings: Settings, email: str, token: str) -> bool:
    message = EmailMessage()
    message["From"] = "invitations@cloud05.example"
    message["To"] = email
    message["Subject"] = "Your Cloud-05 workspace invitation"
    message.set_content(
        "Sign in with the invited address to accept your invitation.\n\n"
        f"{settings.invitation_url}#token={token}\n\n"
        "This invitation is valid for 48 hours."
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=5) as mail:
            mail.send_message(message)
    except (OSError, smtplib.SMTPException):
        logger.warning("Invitation email could not be confirmed by SMTP")
        return False
    return True


@router.get(INVITATIONS_PATH, response_model=list[Invitation])
def list_invitations(organization_id: UUID, request: Request, db: Database):
    with organization_access(request, db, organization_id, "invitation.list", roles=ADMIN_ROLES):
        return db.execute(
            """
            SELECT id, email, created_at, expires_at FROM invitations
            WHERE organization_id = %s AND accepted_at IS NULL AND revoked_at IS NULL
                AND expires_at > clock_timestamp()
            ORDER BY created_at DESC, id
            """,
            (organization_id,),
        ).fetchall()


@router.post(
    INVITATIONS_PATH, response_model=SentInvitation, status_code=status.HTTP_201_CREATED,
    dependencies=[csrf_security],
)
def create_invitation(organization_id: UUID, payload: InvitationCreate, request: Request, db: Database):
    token = secrets.token_urlsafe(32)
    with organization_access(request, db, organization_id, "invitation.create", roles=ADMIN_ROLES, write=True) as session:
        invitation = db.execute(
            """
            INSERT INTO invitations (organization_id, invited_by_user_id, email, token_hash, expires_at)
            VALUES (%s, %s, %s, %s, now() + interval '48 hours')
            RETURNING id, email, created_at, expires_at
            """,
            (organization_id, session.user_id, payload.email.lower(), token_hash(token)),
        ).fetchone()
    email_sent = send_invitation(request.app.state.settings, invitation["email"], token)
    return {**invitation, "email_sent": email_sent}


@router.delete(
    INVITATIONS_PATH + "/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[csrf_security],
)
def cancel_invitation(organization_id: UUID, invitation_id: UUID, request: Request, db: Database):
    with organization_access(request, db, organization_id, "invitation.cancel", roles=ADMIN_ROLES, write=True) as session:
        result = db.execute(
            """
            UPDATE invitations SET revoked_at = clock_timestamp()
            WHERE organization_id = %s AND id = %s AND accepted_at IS NULL AND revoked_at IS NULL
                AND expires_at > clock_timestamp()
            """,
            (organization_id, invitation_id),
        )
        if result.rowcount == 0:
            raise TenantDenied(session, "invitation.cancel", "invitation_unavailable")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/invitations/accept", response_model=OrganizationMembership, dependencies=[csrf_security])
def accept_invitation(payload: InvitationAccept, request: Request, db: Database):
    with db.transaction():
        session = require_session(request, db, lock=True)
        require_csrf(request, session)
        invitation = db.execute(
            """
            UPDATE invitations SET accepted_at = clock_timestamp()
            WHERE token_hash = %s AND email = %s AND accepted_at IS NULL AND revoked_at IS NULL
                AND expires_at > clock_timestamp()
            RETURNING organization_id
            """,
            (token_hash(payload.token), session.email),
        ).fetchone()
        if invitation is None:
            raise HTTPException(404, "Invitation unavailable")

        organization_id = invitation["organization_id"]
        db.execute(
            """
            INSERT INTO memberships (organization_id, user_id, role) VALUES (%s, %s, 'member')
            ON CONFLICT (organization_id, user_id) DO NOTHING
            """,
            (organization_id, session.user_id),
        )
        return db.execute(
            """
            SELECT o.id, o.name, m.role FROM memberships m JOIN organizations o ON o.id = m.organization_id
            WHERE m.user_id = %s AND m.organization_id = %s
            """,
            (session.user_id, organization_id),
        ).fetchone()
