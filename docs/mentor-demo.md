# CLOUD-05 two-company mentor demo

This walkthrough demonstrates tenant isolation, organization switching, and access auditing using synthetic accounts and records.

## Start the demo

Run these commands from the project folder. Start the application first, then load demo records into the local PostgreSQL database.

```powershell
docker compose up --build -d
docker compose exec api python -m backend.demo
```

Enter a temporary password of at least 12 characters when prompted. The four local demo accounts share the password you choose. Rerunning the command keeps existing passwords and records, and restores missing demo records and memberships.

Open [Cloud Workspace](http://localhost:5173). Use separate browser profiles for simultaneous accounts so their session cookies stay separate.

| Email | Company A role | Company B role |
| --- | --- | --- |
| `cloud05.a.owner@example.com` | Owner | |
| `cloud05.b.owner@example.com` | | Owner |
| `cloud05.a.member@example.com` | Member | |
| `cloud05.switcher@example.com` | Admin | Member |

### Run without Docker

With a local PostgreSQL database already running, start the API directly. Use a database account that can create tables. To demonstrate invitations, run a local SMTP inbox on port 1025 or set `SMTP_HOST` and `SMTP_PORT` to the values for your inbox.

```powershell
python -m pip install -r requirements-dev.txt
$env:DATABASE_URL = '<local PostgreSQL connection URL>'
$env:SECURE_COOKIES = 'false'
python -m backend.db
python -m backend.demo
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

In another terminal, run `npm ci` and `npm run dev` from `frontend`, then open the same workspace address.

## Demonstrate isolation

1. Sign in as the Company A member and select Company A. Open **Website Launch** and verify that the task **Review launch checklist** is visible. Confirm that Company B is absent from the organization selector.
2. Sign in as the Company B owner in a different browser profile. Select Company B and open **Inventory Upgrade**. Verify that its task, **Check incoming stock**, is visible and that Company A's project is absent.
3. Sign in as the switcher and select Company A. The role badge says **Admin**, and **Invitations** and **Audit trail** are visible. Switch to Company B. The project changes to **Inventory Upgrade**, the badge says **Member**, and the two admin options disappear.
4. Run the project and task isolation case as shown below. It uses valid Company B record IDs in a Company A session, checks a generic `404` for each relevant method, and confirms the Company B data stays unchanged.

```powershell
python -m pytest -q tests/test_api.py::test_resource_ids_use_tenant_and_parent_scope
```

Set up the test dependencies and `TEST_DATABASE_URL` first. The test creates and drops a separate schema. [Run the PostgreSQL tests](../README.md#run-the-postgresql-tests)

## Show a recorded denial

1. Use the Company A member's browser profile and keep Company A selected. Open [Swagger UI](http://localhost:8000/docs) in another tab in the same profile.
2. Call `GET /organizations` to get Company A's ID. Call `GET /organizations/{organization_id}/audit-events` for Company A. The account has the Member role and receives `403`.
3. Sign in as the Company A owner in a separate browser profile, select Company A, and open **Audit trail**. The denial appears with action **Audit list** and reason **Insufficient role**. Signing in as the Company B owner and checking their audit trail shows only Company B events.

## Demonstrate an invitation

1. In the Company A owner profile, open **Invitations** and invite a new synthetic address such as `cloud05.guest@example.com`.
2. Open [Mailpit](http://localhost:8025) and copy the invitation link into a separate browser profile. Register and sign in with the invited address, then accept the invitation.
3. Select Company A and confirm that the new account has the Member role. The owner can see the new membership in **Members** and change it to Admin.

## Submission evidence

- [Tenant-aware schema diagram](phase-1-design.md#tenant-aware-schema)
- [Authorization test report](authorization-test-report.md)
- [Endpoint-level authorization matrix](authorization-test-matrix.md)
