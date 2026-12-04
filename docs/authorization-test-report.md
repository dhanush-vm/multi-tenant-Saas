# CLOUD-05 API authorization test report

**Result.** 19 of 19 organization-scoped operations passed their cross-tenant isolation checks. The full PostgreSQL suite passed all 16 pytest tests with zero failures and zero skips. The frontend production build and Chrome mentor rehearsal also passed.

## Verification scope

The 2 December 2026 verification used this workspace snapshot on Windows with Python 3.14, PostgreSQL 17, and FastAPI's in-process HTTP test client. The workspace has no Git commit to cite. Each pytest case used a separate database schema with synthetic records.

The tenant-isolation result counts each organization-scoped HTTP method once. It includes projects, tasks, invitations, settings, memberships, and the audit trail. Account-level tests and database checks are tracked alongside those cases.

## Organization-scoped operations

Each path below starts with `/organizations/{org}`. Every listed method checks that an authenticated session cannot use a different organization's scope. The detailed matrix includes anonymous access, role permissions, and state checks. [Authorization test matrix](authorization-test-matrix.md)

| Path | Methods | Verification |
| --- | --- | --- |
| `/projects` | GET, POST | Records and list totals are scoped. A create cannot assign another organization. |
| `/projects/{project}` | GET, PATCH, DELETE | Out-of-scope and unknown project IDs produce the same `404`. Rejected changes preserve the other organization's rows. |
| `/projects/{project}/tasks` | GET, POST | The parent must be a project in the active organization. Rejected creates leave no extra task. |
| `/projects/{project}/tasks/{task}` | GET, PATCH, DELETE | The organization and parent both have to match. Out-of-scope task access produces `404`, and rejected writes preserve data. |
| `/invitations` | GET, POST | Owners and admins can manage pending invites in their active organization. Listing omits invitation tokens. |
| `/invitations/{invitation}` | DELETE | A foreign invitation cannot be canceled and remains redeemable by the invited user. |
| `/settings` | GET, PATCH | Members can read settings in scope. Only owners can change the organization name. |
| `/members` | GET | The directory lists only members of the active organization. |
| `/members/{user}` | PATCH, DELETE | Only the owner can manage scoped members. Role changes and removals preserve other memberships. |
| `/audit-events` | GET | Owners and admins see their own organization's events. Other organization events and internal events stay outside the response. |

## Related checks

- Account tests cover registration, login, session rotation and expiry, organization creation and rollback, switching, CSRF protection, and single-use invitation acceptance.
- PostgreSQL checks cover the tenant relationship between a task and its project. Removal tests verify that existing sessions lose the removed organization and retain other memberships.
- Chrome verified all four seeded accounts, both companies' project data, role-aware switching, a denial visible in Company A's audit trail, and invitation acceptance through a live local SMTP inbox. [Two-company demo](mentor-demo.md)
- The local database, API, and frontend ran directly during verification. Docker Compose and the Mailpit container remain unverified in this environment.

## Reproduce

Set `TEST_DATABASE_URL` to a PostgreSQL test database and install the development requirements before running the suite from the project folder. [Local test setup](../README.md#run-the-postgresql-tests)

```powershell
python -m pytest -q -p no:cacheprovider
```
