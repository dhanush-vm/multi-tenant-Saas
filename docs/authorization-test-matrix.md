# CLOUD-05 API authorization test matrix

Run these integration cases against FastAPI and PostgreSQL. Use synthetic fixtures for Company A and Company B, an owner and admin in A, a member who belongs only to A, and a dual member who is an admin in A and a member in B. Seed both organizations with projects, tasks, invitations, and audit events.

`{org}` is the organization ID. Each organization-scoped method is checked for anonymous access (`401`), a mismatched active organization (`404`), and access by a permitted role. An insufficient role within the active organization returns `403`. The report counts each organization-scoped HTTP method once for the cross-tenant boundary result.

## Account routes

| Route | Allowed case | Denial and state checks |
| --- | --- | --- |
| `POST /auth/register` | A new account can register. | Registration cannot grant membership or set a role. A duplicate normalized email creates no second account. |
| `POST /auth/login` | Valid credentials establish a fresh session. | Invalid credentials produce no session. Expired or revoked sessions cannot authorize protected requests. |
| `GET /auth/session` | An authenticated account retrieves its current organization and CSRF token. | Anonymous, expired, and revoked sessions return `401`. |
| `POST /auth/logout` | An authenticated account revokes its session. | The revoked session cannot be reused. |
| `GET /organizations` | A signed-in user sees their current memberships and roles. | Each organization outside the caller's memberships is absent from the result. Anonymous requests return `401`. |
| `POST /organizations` | A signed-in user creates an organization and its owner membership. | Anonymous requests return `401`. A failed creation leaves neither an organization nor an owner membership. |
| `POST /session/organization` | A dual member switches to a current membership and receives that organization's role. | Selecting an unavailable organization returns a generic `404`. The active organization stays selected after a denial. |
| `POST /invitations/accept` | The authenticated invited account joins as a member. | Unauthenticated, wrong-account, expired, revoked, and reused invitations create no membership. Concurrent acceptance consumes the invitation once. An existing membership keeps its role. |

## Organization routes

| Route | Minimum role | Additional assertions |
| --- | --- | --- |
| `GET /organizations/{org}/settings` | Member | Return settings for the active organization only. |
| `PATCH /organizations/{org}/settings` | Owner | Admins and members cannot change settings. |
| `GET /organizations/{org}/members` | Member | Return only this organization's membership list and each member's role in it. |
| `PATCH /organizations/{org}/members/{user}` | Owner | A user outside the organization resolves to `404`. Ownership changes are rejected. A dual member's role in their other organization is preserved. |
| `DELETE /organizations/{org}/members/{user}` | Owner | A user outside the organization resolves to `404`. The owner cannot be removed. A removed member loses access on subsequent requests, including from an existing session. |
| `GET /organizations/{org}/invitations` | Admin | Members are denied. Results only include pending invitations for the active organization and exclude tokens. |
| `POST /organizations/{org}/invitations` | Admin | Members are denied. Invitations grant the member role and are issued only for the active organization. |
| `DELETE /organizations/{org}/invitations/{invitation}` | Admin | Members are denied. An invitation from another organization resolves to `404` and remains valid. |
| `GET /organizations/{org}/projects` | Member | Results and pagination totals contain only this organization's projects. |
| `POST /organizations/{org}/projects` | Member | The project is assigned to the authorized organization. Client input cannot change its owner organization. |
| `GET`, `PATCH`, `DELETE /organizations/{org}/projects/{project}` | Member | An out-of-scope project returns the same generic `404` as an unknown project. Rejected mutations leave the other company's project and tasks unchanged. |
| `GET`, `POST /organizations/{org}/projects/{project}/tasks` | Member | The parent must belong to the active organization. Tasks appear only under their parent project. Rejected creates leave no task behind. |
| `GET`, `PATCH`, `DELETE /organizations/{org}/projects/{project}/tasks/{task}` | Member | An unavailable parent or task returns the generic `404`. A task valid under a different parent in the same organization also resolves to `404`. An update cannot reassign ownership. |
| `GET /organizations/{org}/audit-events` | Admin | Members are denied. Admins see denials scoped to their own organization. Return no private details from the other organization. |

## Checks across routes

- For all protected mutations, verify that an otherwise valid session without the required CSRF proof is denied.
- After an organization switch, verify that the old organization context is denied, the new organization loads its own records, and the dual member's current role governs the request.
- Verify that a denied read or write creates an audit event visible to the authorized admin of the actor's active organization. Verify that rejected writes make no resource changes and that events without verified organization context are absent from tenant audit responses.
- Verify that the database rejects a task linked to a parent in another organization. Verify that removing a membership also clears active selections for that membership.

## Reporting

Record the run date, commit, environment, endpoint and method, tested role, expected result, and actual result. Report the number of passing cross-tenant cases divided by the total planned cross-tenant cases. The target is 100%, with missing, skipped, and failing cases called out. Follow the same Company A and Company B fixtures in the mentor demo.
