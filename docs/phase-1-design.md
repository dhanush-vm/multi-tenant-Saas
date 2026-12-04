# CLOUD-05 Phase 1 design

Two companies share a project and task workspace. Each organization manages its members, projects, tasks, settings, and audit trail. A person uses one account and can hold a different role in each organization they join.

## Scope and delivery

- Use FastAPI, PostgreSQL, React with TypeScript, pytest, and Docker Compose. The mentor demo runs locally with two seeded organizations.
- The core schedule is six weeks. Weeks seven and eight are available for mentor feedback and fixes. Confirm the submission date and any hosted-demo requirement when Brainreef supplies them.
- Support sign-up, login, logout, organization creation and switching, invitations, roles, project and task management, organization settings, and audit review. Deliver invitation links through a local mail catcher for the demo.
- Submit the tenant-aware schema diagram, the API authorization test report, and the two-organization demo.

## Roles and permissions

| Capability | Owner | Admin | Member |
| --- | --- | --- | --- |
| Read settings and list organization members | Yes | Yes | Yes |
| Create, read, update, and delete projects and tasks | Yes | Yes | Yes |
| Invite members and view pending invitations | Yes | Yes | |
| Cancel pending invitations | Yes | Yes | |
| Read the organization audit trail | Yes | Yes | |
| Update organization settings | Yes | | |
| Change roles and remove members | Yes | | |

Organizations start with their creator as the owner. Invitations grant the member role. Owners can promote or demote members and admins. Ownership is held by one person and cannot be reassigned or removed through the initial API. Creating organizations and accepting invitations are account-level actions.

## Tenant-aware schema

The diagram shows logical relationships. The constraints below define where PostgreSQL must validate organization membership and ownership.

```mermaid
erDiagram
    USERS ||--o{ MEMBERSHIPS : joins
    ORGANIZATIONS ||--|{ MEMBERSHIPS : contains
    USERS ||--o{ SESSIONS : signs_in
    MEMBERSHIPS o|--o{ SESSIONS : selects
    ORGANIZATIONS ||--o{ INVITATIONS : issues
    USERS ||--o{ INVITATIONS : sends
    ORGANIZATIONS ||--o{ PROJECTS : owns
    PROJECTS ||--o{ TASKS : contains
    ORGANIZATIONS ||--o{ TASKS : owns
    ORGANIZATIONS o|--o{ AUDIT_EVENTS : scopes
    USERS o|--o{ AUDIT_EVENTS : acts
```

| Table | Keys and fields |
| --- | --- |
| `users` | `id` primary key. Unique normalized `email`, `password_hash`, `created_at`. |
| `organizations` | `id` primary key. `name`, `created_at`. The organization name is the initial editable setting. |
| `memberships` | Primary key `(organization_id, user_id)`, with foreign keys to organization and user. `role`, `created_at`. Restrict role values and enforce at most one owner per organization with a partial unique index. Create the organization and owner membership in one transaction. |
| `sessions` | `id` primary key, unique `token_hash`, `user_id`, nullable `active_organization_id`, `expires_at`, `revoked_at`. Validate the pair `(active_organization_id, user_id)` against membership when an organization is active. Clear affected session selections in the same transaction before deleting a membership. |
| `invitations` | `id` primary key, `organization_id`, `invited_by_user_id`, normalized `email`, unique `token_hash`, `created_at`, `expires_at`, `accepted_at`, `revoked_at`. |
| `projects` | `id` primary key, `organization_id`, `name`, `description`, `created_at`, `updated_at`. Unique `(organization_id, id)` supports the task foreign key. |
| `tasks` | `id` primary key, `organization_id`, `project_id`, `title`, `status`, `created_at`, `updated_at`. Composite foreign key `(organization_id, project_id)` references projects. Deleting a project deletes its tasks. |
| `audit_events` | `id` primary key, nullable `organization_id` and `actor_user_id`, `action`, `outcome`, `reason_code`, `request_id`, `created_at`. Index organization and timestamp for audit queries. |

Use indexes that start with the organization ID for project lists, task lists, and audit history. User accounts are shared across organizations. Member listings return only the profile fields needed for the selected organization.

## Request authorization

1. Resolve an opaque session cookie to an unexpired, unrevoked server-side session. Use HTTP-only cookies, secure cookies over HTTPS, and CSRF protection for state-changing requests.
2. For organization routes, require the path organization to match the session's active organization. Load current membership and role from PostgreSQL for the request. An organization switch verifies destination membership before updating the session. A request from a stale organization tab is denied.
3. Apply the route's role requirement. Every project or task query uses the authorized organization ID, including list, create, update, and delete operations. Determine ownership server-side. Task routes also constrain the parent project. Keep permission checks and writes in the same transaction and serialize protected writes with membership changes.
4. Return `401` for missing or invalid authentication, `403` for a missing active organization or insufficient role, and a generic `404` for an organization mismatch or an unavailable record in the authorized scope. Preserve the current session selection when a switch is denied. Use a generic `404` for a switch to an unavailable organization.
5. Record denied organization access in an audit transaction that persists independently of rejected resource changes. Attribute the event to the actor's verified active organization when one exists. Events without verified organization context are internal. Keep raw credentials, invitation tokens, and details of resources from other organizations out of audit events and responses.

Invitation acceptance requires an authenticated account whose normalized email matches the invitation. The first acceptance creates membership and consumes the invitation in one transaction. Expired, revoked, and previously used links are rejected. An existing membership keeps its current role.

## Phase handoff

Phase 2 starts with migrations, authentication, organization creation, and invitation and switch flows. Phase 3 adds tenant-owned resources and runs their isolation checks against PostgreSQL. Phase 4 adds administration and audit review. Phase 5 connects the React UI. Phase 6 packages evidence and rehearses the mentor demo.

See the [authorization test matrix](authorization-test-matrix.md) for the route inventory and completion criteria.
