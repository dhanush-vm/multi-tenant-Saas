import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from backend import invitations
from backend.auth import COOKIE
from backend.db import connect, migrate
from backend.demo import demo_id, seed_demo
from backend.main import create_app
from backend.settings import Settings

PASSWORD = "example test password"


@pytest.fixture
def database_url():
    base_url = os.getenv("TEST_DATABASE_URL")
    if not base_url:
        pytest.skip("Set TEST_DATABASE_URL to run PostgreSQL integration tests")

    schema = f"test_{uuid4().hex}"
    with connect(base_url) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            instance_url = make_conninfo(base_url, options=f"-c search_path={schema}")
            migrate(instance_url)
            migrate(instance_url)
            yield instance_url
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture
def app(database_url):
    return create_app(Settings(database_url=database_url, secure_cookies=False))


@pytest.fixture
def outbox(monkeypatch):
    sent = []

    def send(settings, email, token):
        sent.append((email, token))
        return True

    monkeypatch.setattr(invitations, "send_invitation", send)
    return sent


def sign_in(client, email, *, register=True):
    credentials = {"email": email, "password": PASSWORD}
    if register:
        assert client.post("/auth/register", json=credentials).status_code == 201
    response = client.post("/auth/login", json=credentials)
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return response


def select(client, organization_id):
    return client.post("/session/organization", json={"organization_id": organization_id})


def create_org(client, name):
    response = client.post("/organizations", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def invite(client, organization_id, email, outbox):
    response = client.post(f"/organizations/{organization_id}/invitations", json={"email": email})
    assert response.status_code == 201, response.text
    assert response.json()["email_sent"] is True
    assert outbox[-1][0] == email
    token = outbox[-1][1]
    assert token not in response.text
    return response.json()["id"], token


def accept(client, token):
    return client.post("/invitations/accept", json={"token": token})


def test_sessions_and_csrf(app, database_url):
    with TestClient(app) as client, TestClient(app) as old_session:
        assert client.get("/organizations").status_code == 401
        assert client.get("/auth/session").status_code == 401
        assert client.post("/auth/logout").status_code == 401
        assert client.post("/organizations", json={"name": "Anonymous"}).status_code == 401
        assert select(client, str(uuid4())).status_code == 401
        assert client.post("/auth/login", json={"email": "alice@example.com", "password": "invalid"}).status_code == 401
        registration = client.post("/auth/register", json={
            "email": "Alice@example.com", "password": PASSWORD, "role": "owner", "organization_id": str(uuid4()),
        })
        assert registration.status_code == 201
        response = sign_in(client, "Alice@example.com", register=False)
        assert response.json()["user"]["email"] == "alice@example.com"
        assert "HttpOnly" in response.headers["Set-Cookie"]
        assert response.headers["Cache-Control"] == "no-store"
        duplicate = client.post("/auth/register", json={"email": "ALICE@example.com", "password": PASSWORD})
        assert duplicate.status_code == 409
        old_session.cookies.set(COOKIE, client.cookies.get(COOKIE))
        sign_in(client, "alice@example.com", register=False)
        assert old_session.get("/auth/session").status_code == 401
        assert client.post("/organizations", json={"name": "A"}, headers={"X-CSRF-Token": ""}).status_code == 403
        assert client.post("/session/organization", json={"organization_id": str(uuid4())}, headers={"X-CSRF-Token": ""}).status_code == 403
        assert client.post("/auth/logout", headers={"X-CSRF-Token": ""}).status_code == 403
        assert client.get("/organizations").json() == []
        assert client.post("/auth/logout").status_code == 204
        assert client.get("/auth/session").status_code == 401
        sign_in(client, "alice@example.com", register=False)
        with connect(database_url) as db:
            db.execute("UPDATE sessions SET expires_at = now()")
        assert client.get("/auth/session").status_code == 401


def test_failed_organization_creation_rolls_back(app, database_url):
    with TestClient(app) as client, connect(database_url) as db:
        sign_in(client, "alice@example.com")
        db.execute("ALTER TABLE memberships ADD CHECK (role <> 'owner')")
        with pytest.raises(psycopg.errors.CheckViolation):
            client.post("/organizations", json={"name": "Failed organization"})
        assert db.execute("SELECT count(*) AS total FROM organizations").fetchone()["total"] == 0
        assert client.get("/organizations").json() == []


def test_organization_switch_and_denial_audit(app, database_url, outbox):
    with TestClient(app) as alice, TestClient(app) as bob:
        sign_in(alice, "alice@example.com")
        sign_in(bob, "bob@example.com")
        company_a = create_org(alice, "Company A")
        company_b = create_org(bob, "Company B")
        assert [item["id"] for item in alice.get("/organizations").json()] == [company_a]
        assert select(alice, company_a).json()["role"] == "owner"
        denied = select(alice, company_b)
        assert denied.status_code == 404
        assert denied.json() == {"detail": "Not found"}
        assert alice.get("/auth/session").json()["active_organization_id"] == company_a
        assert select(bob, company_b).status_code == 200
        _, token = invite(bob, company_b, "alice@example.com", outbox)
        assert accept(alice, token).json()["role"] == "member"
        assert select(alice, company_b).json()["role"] == "member"
        assert alice.get(f"/organizations/{company_a}/invitations").status_code == 404
        assert alice.get(f"/organizations/{company_b}/invitations").status_code == 403
        assert select(alice, company_a).json()["role"] == "owner"
        with connect(database_url) as db:
            rows = db.execute("SELECT organization_id, action, outcome, reason_code FROM audit_events").fetchall()
        assert {(str(row["organization_id"]), row["reason_code"]) for row in rows} == {
            (company_a, "organization_unavailable"),
            (company_b, "organization_mismatch"),
            (company_b, "insufficient_role"),
        }
        assert all(row["outcome"] == "denied" for row in rows)


def test_invitation_lifecycle(app, database_url, outbox):
    with TestClient(app) as owner, TestClient(app) as member, TestClient(app) as anonymous:
        sign_in(owner, "owner@example.com")
        sign_in(member, "member@example.com")
        organization = create_org(owner, "Company A")
        assert select(owner, organization).status_code == 200
        path = f"/organizations/{organization}/invitations"
        revoked_id, revoked = invite(owner, organization, "member@example.com", outbox)
        assert owner.delete(f"{path}/{revoked_id}").status_code == 204
        expired_id, expired = invite(owner, organization, "member@example.com", outbox)
        with connect(database_url) as db:
            db.execute("UPDATE invitations SET expires_at = now() WHERE id = %s", (expired_id,))
        active_id, active = invite(owner, organization, "member@example.com", outbox)
        assert [item["id"] for item in owner.get(path).json()] == [active_id]
        assert accept(anonymous, active).status_code == 401
        assert member.post("/invitations/accept", json={"token": active}, headers={"X-CSRF-Token": ""}).status_code == 403
        assert accept(owner, active).status_code == 404
        for token in (revoked, expired):
            assert accept(member, token).status_code == 404
        assert member.get("/organizations").json() == []
        assert accept(member, active).status_code == 200
        assert accept(member, active).status_code == 404
        assert owner.get(path).json() == []
        _, owner_invite = invite(owner, organization, "owner@example.com", outbox)
        assert accept(owner, owner_invite).json()["role"] == "owner"


def test_concurrent_acceptance_consumes_an_invitation_once(app, outbox):
    with TestClient(app) as owner, TestClient(app) as member, TestClient(app) as other_session:
        sign_in(owner, "owner@example.com")
        sign_in(member, "member@example.com")
        sign_in(other_session, "member@example.com", register=False)
        organization = create_org(owner, "Company A")
        assert select(owner, organization).status_code == 200
        _, token = invite(owner, organization, "member@example.com", outbox)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda client: accept(client, token).status_code, (member, other_session)))
        assert sorted(results) == [200, 404]
        assert [item["id"] for item in member.get("/organizations").json()] == [organization]


def test_database_enforces_tenant_relationships(app, database_url):
    with TestClient(app) as client, connect(database_url) as db:
        user = sign_in(client, "owner@example.com").json()["user"]["id"]
        company_a = create_org(client, "Company A")
        company_b = create_org(client, "Company B")
        project = db.execute(
            "INSERT INTO projects (organization_id, name) VALUES (%s, 'Test project') RETURNING id",
            (company_a,),
        ).fetchone()["id"]
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            db.execute(
                "INSERT INTO tasks (organization_id, project_id, title) VALUES (%s, %s, 'Test task')",
                (company_b, project),
            )
        db.execute("INSERT INTO tasks (organization_id, project_id, title) VALUES (%s, %s, 'Test task')", (company_a, project))
        db.execute("DELETE FROM projects WHERE id = %s", (project,))
        assert db.execute("SELECT count(*) AS total FROM tasks").fetchone()["total"] == 0
        assert db.execute("SELECT count(*) AS total FROM memberships WHERE user_id = %s", (user,)).fetchone()["total"] == 2


@pytest.fixture
def workspaces(app, outbox):
    with TestClient(app) as member, TestClient(app) as owner, TestClient(app) as anonymous:
        sign_in(owner, "owner@example.com")
        sign_in(member, "member@example.com")
        org_a = create_org(owner, "Company A")
        org_b = create_org(owner, "Company B")
        assert select(owner, org_a).status_code == 200
        _, token = invite(owner, org_a, "member@example.com", outbox)
        assert accept(member, token).json()["role"] == "member"
        assert select(member, org_a).status_code == 200
        assert select(owner, org_b).status_code == 200
        yield member, owner, anonymous, org_a, org_b


def create_project(client, path, name):
    response = client.post(path, json={"name": name})
    assert response.status_code == 201, response.text
    return f"{path}/{response.json()['id']}"


def create_task(client, project, title):
    response = client.post(f"{project}/tasks", json={"title": title})
    assert response.status_code == 201, response.text
    return f"{project}/tasks/{response.json()['id']}"


def test_member_can_manage_projects_and_tasks(workspaces):
    member, _, _, org_a, org_b = workspaces
    path = f"/organizations/{org_a}/projects"
    project = create_project(member, path, "Roadmap")
    assert member.get(project).json()["organization_id"] == org_a
    assert member.patch(project, json={"description": "Plan the release"}).json()["name"] == "Roadmap"
    assert member.patch(project, json={"description": ""}).json()["description"] == ""
    assert member.patch(project, json={"name": None}).status_code == 422
    assert member.patch(project, json={}).status_code == 422
    assert member.post(path, json={"name": "Other tenant", "organization_id": org_b}).status_code == 422
    assert member.patch(project, json={"organization_id": org_b}).status_code == 422

    task = create_task(member, project, "Prepare demo")
    assert member.get(task).json()["status"] == "todo"
    updated = member.patch(task, json={"status": "done"})
    assert updated.json()["title"] == "Prepare demo"
    assert updated.json()["status"] == "done"
    assert member.patch(task, json={"project_id": str(uuid4())}).status_code == 422
    assert member.patch(task, json={"status": "unknown"}).status_code == 422
    assert member.delete(task).status_code == 204
    assert member.get(task).status_code == 404

    create_task(member, project, "Remaining task")
    sibling = create_project(member, path, "Other project")
    sibling_task = create_task(member, sibling, "Keep this task")
    assert member.delete(project).status_code == 204
    assert member.get(f"{project}/tasks").status_code == 404
    assert member.get(sibling_task).status_code == 200


RESOURCE_METHODS = (
    ("GET", "", None, "project.list"),
    ("POST", "", {"name": "New project"}, "project.create"),
    ("GET", "/{project}", None, "project.read"),
    ("PATCH", "/{project}", {"name": "Changed project"}, "project.update"),
    ("DELETE", "/{project}", None, "project.delete"),
    ("GET", "/{project}/tasks", None, "task.list"),
    ("POST", "/{project}/tasks", {"title": "New task"}, "task.create"),
    ("GET", "/{project}/tasks/{task}", None, "task.read"),
    ("PATCH", "/{project}/tasks/{task}", {"title": "Changed task"}, "task.update"),
    ("DELETE", "/{project}/tasks/{task}", None, "task.delete"),
)


def test_every_resource_method_requires_an_authorized_session(workspaces, database_url):
    member, owner, anonymous, org_a, org_b = workspaces
    path_a, path_b = (f"/organizations/{org}/projects" for org in (org_a, org_b))
    project_a = create_project(member, path_a, "A project")
    project_b = create_project(owner, path_b, "B private project")
    task_a = create_task(member, project_a, "A task")
    task_b = create_task(owner, project_b, "B private task")
    original_b = (owner.get(project_b).json(), owner.get(task_b).json())

    for method, suffix, payload, action in RESOURCE_METHODS:
        own = path_a + suffix.format(project=project_a.split("/")[-1], task=task_a.split("/")[-1])
        other = path_b + suffix.format(project=project_b.split("/")[-1], task=task_b.split("/")[-1])
        body = {"json": payload} if payload is not None else {}
        assert anonymous.request(method, own, **body).status_code == 401, action
        response = member.request(method, other, **body)
        assert response.status_code == 404, action
        assert response.json() == {"detail": "Not found"}, action
        if method != "GET":
            assert member.request(method, own, headers={"X-CSRF-Token": ""}, **body).status_code == 403, action

    assert (owner.get(project_b).json(), owner.get(task_b).json()) == original_b
    assert owner.get(path_b).json()["total"] == 1
    assert owner.get(f"{project_b}/tasks").json()["total"] == 1
    with connect(database_url) as db:
        events = db.execute("SELECT * FROM audit_events WHERE reason_code = 'organization_mismatch'").fetchall()
    assert {event["action"] for event in events} == {case[3] for case in RESOURCE_METHODS}
    assert len(events) == len(RESOURCE_METHODS)
    assert all(str(event["organization_id"]) == org_a and event["outcome"] == "denied" for event in events)
    assert org_b not in str(events)


def test_resource_ids_use_tenant_and_parent_scope(workspaces):
    member, owner, _, org_a, org_b = workspaces
    path_a, path_b = (f"/organizations/{org}/projects" for org in (org_a, org_b))
    project_a = create_project(member, path_a, "A project")
    project_b = create_project(owner, path_b, "B project")
    task_a = create_task(member, project_a, "A task")
    task_b = create_task(owner, project_b, "B task")
    sibling_a = create_project(member, path_a, "A sibling")
    original_a = member.get(task_a).json()
    original_b = (owner.get(project_b).json(), owner.get(task_b).json())

    for method, suffix, payload, action in RESOURCE_METHODS:
        if not suffix:
            continue
        body = {"json": payload} if payload is not None else {}
        unknown = path_a + suffix.format(project=uuid4(), task=uuid4())
        denied = member.request(method, unknown, **body)
        assert denied.status_code == 404, action
        project_id = project_b.split("/")[-1]
        task_id = task_b.split("/")[-1]
        response = member.request(method, path_a + suffix.format(project=project_id, task=task_id), **body)
        assert (response.status_code, response.json()) == (denied.status_code, denied.json()), action
        if "{task}" in suffix:
            for invalid in (f"{project_a}/tasks/{task_id}", f"{sibling_a}/tasks/{task_a.split('/')[-1]}"):
                response = member.request(method, invalid, **body)
                assert (response.status_code, response.json()) == (404, denied.json()), action

    assert member.get(task_a).json() == original_a
    assert (owner.get(project_b).json(), owner.get(task_b).json()) == original_b
    assert owner.get(f"{project_b}/tasks").json()["total"] == 1


def test_pagination_and_context_switch_keep_results_scoped(workspaces):
    member, owner, _, org_a, org_b = workspaces
    path_a, path_b = (f"/organizations/{org}/projects" for org in (org_a, org_b))
    project_a = create_project(member, path_a, "A project")
    create_project(member, path_a, "A second project")
    create_task(member, project_a, "A task")
    create_task(member, project_a, "A second task")

    project_b = create_project(owner, path_b, "B project")
    create_task(owner, project_b, "B task")
    assert owner.get(path_b).json()["total"] == 1

    for path in (path_a, f"{project_a}/tasks"):
        page = member.get(path, params={"limit": 1, "offset": 1}).json()
        assert page["total"] == 2
        assert [item["organization_id"] for item in page["items"]] == [org_a]
        assert member.get(path, params={"limit": 1, "offset": 20}).json() == {"items": [], "total": 2}

    assert select(owner, org_a).status_code == 200
    assert owner.get(path_b).status_code == 404
    assert owner.get(f"{project_b}/tasks").status_code == 404
    assert owner.get(path_a).json()["total"] == 2


def test_settings_and_member_directory_follow_current_scope(workspaces):
    member, owner, anonymous, org_a, org_b = workspaces
    path_a, path_b = (f"/organizations/{org}" for org in (org_a, org_b))
    owner_id = owner.get("/auth/session").json()["user"]["id"]
    member_id = member.get("/auth/session").json()["user"]["id"]
    routes = (
        ("GET", "/settings", None),
        ("PATCH", "/settings", {"name": "Renamed"}),
        ("GET", "/members", None),
        ("PATCH", f"/members/{owner_id}", {"role": "admin"}),
        ("DELETE", f"/members/{owner_id}", None),
        ("GET", "/audit-events", None),
    )
    for method, suffix, payload in routes:
        body = {"json": payload} if payload is not None else {}
        assert anonymous.request(method, path_a + suffix, **body).status_code == 401
        assert member.request(method, path_b + suffix, **body).status_code == 404
        if method != "GET":
            response = owner.request(method, path_b + suffix, headers={"X-CSRF-Token": ""}, **body)
            assert response.status_code == 403

    assert member.get(path_a + "/settings").json() == {"id": org_a, "name": "Company A"}
    assert {row["email"] for row in member.get(path_a + "/members").json()} == {
        "member@example.com", "owner@example.com",
    }
    assert [row["user_id"] for row in owner.get(path_b + "/members").json()] == [owner_id]
    assert owner.patch(path_b + f"/members/{member_id}", json={"role": "admin"}).status_code == 404
    assert owner.delete(path_b + f"/members/{member_id}").status_code == 404
    assert member.patch(path_a + "/settings", json={"name": "Denied"}).status_code == 403
    assert member.patch(path_a + f"/members/{owner_id}", json={"role": "member"}).status_code == 403
    assert member.delete(path_a + f"/members/{owner_id}").status_code == 403

    assert select(owner, org_a).status_code == 200
    assert owner.patch(path_a + "/settings", json={"name": " Renamed A "}).json()["name"] == "Renamed A"
    assert member.get(path_a + "/settings").json()["name"] == "Renamed A"
    assert owner.patch(path_a + f"/members/{owner_id}", json={"role": "member"}).status_code == 403
    assert owner.delete(path_a + f"/members/{owner_id}").status_code == 403
    assert owner.patch(path_a + f"/members/{member_id}", json={"role": "owner"}).status_code == 422
    assert select(owner, org_b).status_code == 200
    assert owner.get(path_b + "/settings").json()["name"] == "Company B"


def test_role_changes_apply_to_existing_session_and_only_one_organization(workspaces, outbox):
    member, owner, _, org_a, org_b = workspaces
    path_a, path_b = (f"/organizations/{org}" for org in (org_a, org_b))
    _, token = invite(owner, org_b, "member@example.com", outbox)
    assert accept(member, token).json()["role"] == "member"
    assert select(owner, org_a).status_code == 200
    member_id = member.get("/auth/session").json()["user"]["id"]
    role_path = path_a + f"/members/{member_id}"

    assert member.get(path_a + "/audit-events").status_code == 403
    assert owner.patch(role_path, json={"role": "admin"}).json()["role"] == "admin"
    assert member.get(path_a + "/audit-events").status_code == 200
    assert member.get(path_a + "/invitations").status_code == 200
    assert member.patch(path_a + "/settings", json={"name": "Denied"}).status_code == 403
    assert member.patch(role_path, json={"role": "member"}).status_code == 403
    assert member.delete(role_path).status_code == 403
    assert {row["id"]: row["role"] for row in member.get("/organizations").json()} == {
        org_a: "admin", org_b: "member",
    }
    assert owner.patch(role_path, json={"role": "member"}).json()["role"] == "member"
    assert member.get(path_a + "/audit-events").status_code == 403
    assert member.get(path_a + "/invitations").status_code == 403
    assert select(member, org_b).json()["role"] == "member"
    assert member.get(path_b + "/settings").status_code == 200


def test_member_removal_clears_all_active_selections_atomically(workspaces, app, database_url, outbox):
    member, owner, _, org_a, org_b = workspaces
    _, token = invite(owner, org_b, "member@example.com", outbox)
    assert accept(member, token).status_code == 200
    assert select(owner, org_a).status_code == 200
    member_id = member.get("/auth/session").json()["user"]["id"]
    role_path = f"/organizations/{org_a}/members/{member_id}"

    with TestClient(app) as second, TestClient(app) as other:
        sign_in(second, "member@example.com", register=False)
        sign_in(other, "member@example.com", register=False)
        assert select(second, org_a).status_code == 200
        assert select(other, org_b).status_code == 200

        with connect(database_url) as db, db.transaction():
            db.execute("SELECT id FROM sessions WHERE user_id = %s AND active_organization_id = %s FOR UPDATE", (member_id, org_a))
            assert owner.delete(role_path).status_code == 409

        assert member.get("/auth/session").json()["active_organization_id"] == org_a
        assert owner.delete(role_path).status_code == 204
        assert owner.delete(role_path).status_code == 404
        for former_session in (member, second):
            assert former_session.get("/auth/session").json()["active_organization_id"] is None
            assert former_session.get(f"/organizations/{org_a}/projects").status_code == 403
            assert select(former_session, org_a).status_code == 404
        assert other.get("/auth/session").json()["active_organization_id"] == org_b
        assert other.get(f"/organizations/{org_b}/settings").status_code == 200
        assert [row["id"] for row in member.get("/organizations").json()] == [org_b]


def test_audit_reader_lists_only_its_own_scoped_events(workspaces, database_url):
    member, owner, _, org_a, org_b = workspaces
    path_a, path_b = (f"/organizations/{org}" for org in (org_a, org_b))
    assert member.get(path_b + "/projects").status_code == 404
    assert owner.get(path_a + "/settings").status_code == 404
    with connect(database_url) as db:
        db.execute(
            """
            INSERT INTO audit_events (action, outcome, reason_code, request_id)
            VALUES ('internal.only', 'denied', 'internal', %s)
            """,
            (uuid4(),),
        )

    page = owner.get(path_b + "/audit-events").json()
    assert page["total"] == 1
    assert [event["action"] for event in page["items"]] == ["settings.read"]
    assert select(owner, org_a).status_code == 200
    page = owner.get(path_a + "/audit-events", params={"limit": 1}).json()
    assert page["total"] == 1
    assert [event["action"] for event in page["items"]] == ["project.list"]
    assert page["items"][0]["outcome"] == "denied"
    assert org_b not in str(page)
    assert owner.get(path_a + "/audit-events", params={"offset": 5}).json() == {"items": [], "total": 1}


def test_invitation_operations_enforce_scope_and_privileges(workspaces, outbox):
    member, owner, anonymous, org_a, org_b = workspaces
    path_a, path_b = (f"/organizations/{org}/invitations" for org in (org_a, org_b))
    invitation_id, token = invite(owner, org_b, "member@example.com", outbox)
    original = owner.get(path_b).json()
    assert token not in str(original)

    for method, suffix, payload in (
        ("GET", "", None),
        ("POST", "", {"email": "new@example.com"}),
        ("DELETE", f"/{invitation_id}", None),
    ):
        body = {"json": payload} if payload else {}
        assert anonymous.request(method, path_a + suffix, **body).status_code == 401
        assert member.request(method, path_a + suffix, **body).status_code == 403
        denied = member.request(method, path_b + suffix, **body)
        assert (denied.status_code, denied.json()) == (404, {"detail": "Not found"})
        if method != "GET":
            assert owner.request(method, path_b + suffix, headers={"X-CSRF-Token": ""}, **body).status_code == 403

    assert select(owner, org_a).status_code == 200
    assert owner.get(path_a).json() == []
    denied = owner.delete(f"{path_a}/{invitation_id}")
    assert (denied.status_code, denied.json()) == (404, {"detail": "Not found"})
    assert select(owner, org_b).status_code == 200
    assert owner.get(path_b).json() == original
    assert accept(member, token).status_code == 200


def test_demo_seed_is_repeatable_and_uses_scoped_memberships(app, database_url):
    seed_demo(database_url, PASSWORD)
    seed_demo(database_url, "different password supplied on rerun")
    company_a, company_b = str(demo_id("company-a")), str(demo_id("company-b"))
    with TestClient(app) as switcher, TestClient(app) as member:
        sign_in(member, "cloud05.a.member@example.com", register=False)
        assert [row["id"] for row in member.get("/organizations").json()] == [company_a]
        assert select(member, company_b).status_code == 404
        sign_in(switcher, "cloud05.switcher@example.com", register=False)
        for organization_id, role, project_name, task_title in (
            (company_a, "admin", "Website Launch", "Review launch checklist"),
            (company_b, "member", "Inventory Upgrade", "Check incoming stock"),
        ):
            assert select(switcher, organization_id).json()["role"] == role
            path = f"/organizations/{organization_id}/projects"
            projects = switcher.get(path).json()
            assert projects["total"] == 1
            project = projects["items"][0]
            assert project["name"] == project_name
            tasks = switcher.get(f"{path}/{project['id']}/tasks").json()
            assert [task["title"] for task in tasks["items"]] == [task_title]
