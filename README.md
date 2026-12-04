# CLOUD-05 Multi-Tenant SaaS Infrastructure

The workspace backend supports accounts, organization memberships, invitations, projects, tasks, and organization administration. A person can belong to several organizations and switch the active organization within a session.

## Mentor submission

- [Two-company demo and seeded accounts](docs/mentor-demo.md)
- [Tenant-aware schema diagram](docs/phase-1-design.md#tenant-aware-schema)
- [API authorization test report](docs/authorization-test-report.md)

## Run the local workspace

```powershell
docker compose up --build
```

Open [Cloud Workspace](http://localhost:5173) to register, sign in, and create an organization. Use [Mailpit](http://localhost:8025) to open test invitation links. [FastAPI Swagger UI](http://localhost:8000/docs) remains available for direct API calls.

PostgreSQL listens locally on port 5432. The API applies pending migrations before serving requests. The Compose configuration uses local demo credentials and HTTP cookies. Set `DATABASE_URL` for a separate database and leave `SECURE_COOKIES` enabled when serving the API over HTTPS.

For frontend development against a running API, start the API and its dependencies without the `web` service, then run Vite on the same port as the Compose frontend.

```powershell
docker compose up --build api
```

```powershell
cd frontend
npm ci
npm run dev
```

Vite proxies same-origin API requests to `http://127.0.0.1:8000`. Set `CLOUD05_API_URL` before starting Vite if the API uses a different address.

## Try the account and invitation flow

1. Register with `POST /auth/register` and sign in with `POST /auth/login`. The browser stores the session cookie. Click **Authorize** in Swagger UI and enter the response's `csrf_token` as the value of `X-CSRF-Token`. Update it after each login. `GET /auth/session` recovers the token after a refresh.
2. Create an organization with `POST /organizations` and save its `id`. Select it with `POST /session/organization` using `{"organization_id":"<id>"}`. Creation grants you the owner role.
3. Invite a second address with `POST /organizations/{organization_id}/invitations`. Find the message in Mailpit. If the response reports `email_sent: false`, cancel that invitation and retry after SMTP is available.
4. Open the Mailpit link in a separate browser session and sign in as the invited address to accept it. For a direct API check, copy the token after `#token=` and send it to `POST /invitations/accept` as `{"token":"<token>"}` while signed in as the invited account.
5. Use `GET /organizations` to see your memberships, then select the new organization. The invitation grants the member role.

## Try projects and tasks

1. Select an organization, then create a project with `POST /organizations/{organization_id}/projects` using a `name` and optional `description`.
2. Create a task with `POST /organizations/{organization_id}/projects/{project_id}/tasks` using a `title` and optional `status`. The status defaults to `todo`. A task can move to `in_progress` or `done`.
3. Use `GET`, `PATCH`, or `DELETE` on an individual project or task. Supply only the fields you want to change in a `PATCH`. Deleting a project also deletes its tasks.
4. Project and task list responses contain `items` and a scoped `total`. Use `limit` and `offset` to page through results.

## Try organization administration

- Members can read `/organizations/{organization_id}/settings` and `/organizations/{organization_id}/members` in their active organization.
- Owners can update the organization name or change a user's role between `member` and `admin`. Roles take effect on subsequent requests, including in existing sessions.
- Owners can remove a member with `DELETE /organizations/{organization_id}/members/{user_id}`. The API clears that organization from the member's active sessions and preserves their other memberships. If a concurrent request locks one of those sessions, removal returns `409` and can be retried.
- Owners and admins can read `/organizations/{organization_id}/audit-events`. The response contains `items` and a scoped `total`, with optional `limit` and `offset` parameters.

## Run the PostgreSQL tests

With the local database running, install the development dependencies and run pytest from the workspace. The tests create and drop an isolated schema for each case.

```powershell
python -m pip install -r requirements-dev.txt
$env:TEST_DATABASE_URL = 'postgresql://cloud05:cloud05@localhost:5432/cloud05'
python -m pytest -q
```

If you already have a PostgreSQL server, point `TEST_DATABASE_URL` at a test database where the account can create schemas.

The [Phase 1 design](docs/phase-1-design.md) describes tenant boundaries and role permissions. The [authorization test matrix](docs/authorization-test-matrix.md) tracks the checks planned across all phases.
