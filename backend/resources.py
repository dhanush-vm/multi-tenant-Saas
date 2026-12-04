from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from .auth import Session, csrf_security
from .db import Database
from .organizations import TenantDenied, organization_access
from .pagination import Page, PageLimit, PageOffset

router = APIRouter(prefix="/organizations/{organization_id}/projects", tags=["Projects and tasks"])
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^\x00]*$")]
Description = Annotated[str, StringConstraints(max_length=4000, pattern=r"^[^\x00]*$")]
TaskStatus = Literal["todo", "in_progress", "done"]


class ResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResourcePatch(ResourceInput):
    @model_validator(mode="after")
    def require_changes(self):
        changes = self.model_dump(exclude_unset=True)
        if not changes or None in changes.values():
            raise ValueError("Supply at least one field and use non-null values")
        return self


class ProjectCreate(ResourceInput):
    name: Name
    description: Description = ""


class ProjectPatch(ResourcePatch):
    name: Name | None = None
    description: Description | None = None


class TaskCreate(ResourceInput):
    title: Name
    status: TaskStatus = "todo"


class TaskPatch(ResourcePatch):
    title: Name | None = None
    status: TaskStatus | None = None


class Project(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    description: str
    created_at: datetime
    updated_at: datetime


class Task(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    title: str
    status: TaskStatus
    created_at: datetime
    updated_at: datetime


def require_project(db: Database, session: Session, organization_id: UUID, project_id: UUID, action: str) -> None:
    row = db.execute(
        "SELECT id FROM projects WHERE organization_id = %s AND id = %s FOR KEY SHARE",
        (organization_id, project_id),
    ).fetchone()
    if row is None:
        raise TenantDenied(session, action, "project_unavailable")


@router.get("", response_model=Page[Project])
def list_projects(organization_id: UUID, request: Request, db: Database, limit: PageLimit = 25, offset: PageOffset = 0):
    with organization_access(request, db, organization_id, "project.list"):
        return db.execute(
            """
            WITH scoped AS NOT MATERIALIZED (SELECT * FROM projects WHERE organization_id = %s),
                 page AS (SELECT * FROM scoped ORDER BY created_at DESC, id LIMIT %s OFFSET %s)
            SELECT (SELECT count(*) FROM scoped) AS total,
                   coalesce(jsonb_agg(to_jsonb(page) ORDER BY created_at DESC, id), '[]') AS items
            FROM page
            """,
            (organization_id, limit, offset),
        ).fetchone()


@router.post("", response_model=Project, status_code=status.HTTP_201_CREATED, dependencies=[csrf_security])
def create_project(organization_id: UUID, payload: ProjectCreate, request: Request, db: Database):
    with organization_access(request, db, organization_id, "project.create", write=True):
        return db.execute(
            "INSERT INTO projects (organization_id, name, description) VALUES (%s, %s, %s) RETURNING *",
            (organization_id, payload.name, payload.description),
        ).fetchone()


@router.get("/{project_id}", response_model=Project)
def get_project(organization_id: UUID, project_id: UUID, request: Request, db: Database):
    action = "project.read"
    with organization_access(request, db, organization_id, action) as session:
        row = db.execute(
            "SELECT * FROM projects WHERE organization_id = %s AND id = %s", (organization_id, project_id)
        ).fetchone()
        if row is None:
            raise TenantDenied(session, action, "project_unavailable")
        return row


@router.patch("/{project_id}", response_model=Project, dependencies=[csrf_security])
def update_project(organization_id: UUID, project_id: UUID, payload: ProjectPatch, request: Request, db: Database):
    action = "project.update"
    with organization_access(request, db, organization_id, action, write=True) as session:
        row = db.execute(
            """
            UPDATE projects SET name = coalesce(%s, name), description = coalesce(%s, description),
                updated_at = clock_timestamp()
            WHERE organization_id = %s AND id = %s RETURNING *
            """,
            (payload.name, payload.description, organization_id, project_id),
        ).fetchone()
        if row is None:
            raise TenantDenied(session, action, "project_unavailable")
        return row


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[csrf_security])
def delete_project(organization_id: UUID, project_id: UUID, request: Request, db: Database):
    action = "project.delete"
    with organization_access(request, db, organization_id, action, write=True) as session:
        result = db.execute("DELETE FROM projects WHERE organization_id = %s AND id = %s", (organization_id, project_id))
        if result.rowcount == 0:
            raise TenantDenied(session, action, "project_unavailable")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{project_id}/tasks", response_model=Page[Task])
def list_tasks(
    organization_id: UUID, project_id: UUID, request: Request, db: Database,
    limit: PageLimit = 25, offset: PageOffset = 0,
):
    action = "task.list"
    with organization_access(request, db, organization_id, action) as session:
        require_project(db, session, organization_id, project_id, action)
        return db.execute(
            """
            WITH scoped AS NOT MATERIALIZED (SELECT * FROM tasks WHERE organization_id = %s AND project_id = %s),
                 page AS (SELECT * FROM scoped ORDER BY created_at DESC, id LIMIT %s OFFSET %s)
            SELECT (SELECT count(*) FROM scoped) AS total,
                   coalesce(jsonb_agg(to_jsonb(page) ORDER BY created_at DESC, id), '[]') AS items
            FROM page
            """,
            (organization_id, project_id, limit, offset),
        ).fetchone()


@router.post("/{project_id}/tasks", response_model=Task, status_code=status.HTTP_201_CREATED, dependencies=[csrf_security])
def create_task(organization_id: UUID, project_id: UUID, payload: TaskCreate, request: Request, db: Database):
    action = "task.create"
    with organization_access(request, db, organization_id, action, write=True) as session:
        require_project(db, session, organization_id, project_id, action)
        return db.execute(
            "INSERT INTO tasks (organization_id, project_id, title, status) VALUES (%s, %s, %s, %s) RETURNING *",
            (organization_id, project_id, payload.title, payload.status),
        ).fetchone()


@router.get("/{project_id}/tasks/{task_id}", response_model=Task)
def get_task(organization_id: UUID, project_id: UUID, task_id: UUID, request: Request, db: Database):
    action = "task.read"
    with organization_access(request, db, organization_id, action) as session:
        row = db.execute(
            "SELECT * FROM tasks WHERE organization_id = %s AND project_id = %s AND id = %s",
            (organization_id, project_id, task_id),
        ).fetchone()
        if row is None:
            raise TenantDenied(session, action, "task_unavailable")
        return row


@router.patch("/{project_id}/tasks/{task_id}", response_model=Task, dependencies=[csrf_security])
def update_task(
    organization_id: UUID, project_id: UUID, task_id: UUID, payload: TaskPatch, request: Request, db: Database
):
    action = "task.update"
    with organization_access(request, db, organization_id, action, write=True) as session:
        row = db.execute(
            """
            UPDATE tasks SET title = coalesce(%s, title), status = coalesce(%s, status),
                updated_at = clock_timestamp()
            WHERE organization_id = %s AND project_id = %s AND id = %s RETURNING *
            """,
            (payload.title, payload.status, organization_id, project_id, task_id),
        ).fetchone()
        if row is None:
            raise TenantDenied(session, action, "task_unavailable")
        return row


@router.delete("/{project_id}/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[csrf_security])
def delete_task(organization_id: UUID, project_id: UUID, task_id: UUID, request: Request, db: Database):
    action = "task.delete"
    with organization_access(request, db, organization_id, action, write=True) as session:
        result = db.execute(
            "DELETE FROM tasks WHERE organization_id = %s AND project_id = %s AND id = %s",
            (organization_id, project_id, task_id),
        )
        if result.rowcount == 0:
            raise TenantDenied(session, action, "task_unavailable")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
