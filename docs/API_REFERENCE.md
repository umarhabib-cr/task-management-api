# API Reference

Base URL in Development: http://localhost:8000. Versioned routes use /api/v1. JSON request and response bodies use snake_case fields. Protected endpoints require:

~~~http
Authorization: Bearer ACCESS_TOKEN
~~~

## Authentication

### Register

POST /api/v1/auth/register

~~~json
{
  "email": "alex@example.com",
  "full_name": "Alex Morgan",
  "password": "a-secure-password-with-12-plus"
}
~~~

Creates a member account. Password length must be 12–128 characters. Email is normalized to lowercase and globally unique. Returns 201 Created with the public user record.

### Login

POST /api/v1/auth/login

Uses OAuth2 password form fields username (email) and password, as standard for FastAPI OAuth2 password bearer:

~~~http
Content-Type: application/x-www-form-urlencoded

username=alex%40example.com&password=a-secure-password-with-12-plus
~~~

Returns:

~~~json
{
  "access_token": "<jwt>",
  "refresh_token": "<opaque-random-token>",
  "token_type": "bearer",
  "expires_in": 1800
}
~~~

The access-token lifetime is controlled by ACCESS_TOKEN_EXPIRE_MINUTES (default 30). Refresh tokens are opaque random values with a 30-day expiry and SHA-256 hashes stored in PostgreSQL.

### Refresh

POST /api/v1/auth/refresh

~~~json
{ "refresh_token": "<opaque-random-token>" }
~~~

Consumes the supplied refresh token and issues a replacement pair. The previous token is revoked and linked to the replacement hash. A token already rotated cannot be used again; detected reuse revokes the account's other active refresh sessions and returns 401.

### Logout and session revocation

- POST /api/v1/auth/logout — body { "refresh_token": "..." }; idempotently revokes the supplied token.
- POST /api/v1/auth/logout-all — authenticated; revokes every active refresh session belonging to the current account.
- POST /api/v1/auth/change-password — authenticated; body { "current_password": "...", "new_password": "..." }. The new password must be at least 12 characters. All active refresh sessions are revoked after a successful change.

Access JWTs remain valid until their expiry because the API does not maintain a per-token JWT denylist. Requests using an inactive account are rejected.

### Current account

GET /api/v1/auth/me

Returns the authenticated user's ID, email, full name, role, creation date, and active status.

## Administration

All endpoints require the global admin role.

- GET /api/v1/admin/users?skip=0&limit=50 — list accounts. limit is 1–100.
- PATCH /api/v1/admin/users/{user_id}/role — body { "role": "admin" | "member" }.
- PATCH /api/v1/admin/users/{user_id}/status — body { "is_active": true | false }.

The API blocks deactivation or demotion of the last active administrator and prevents an administrator from deactivating their own account. Deactivating another account revokes its active refresh sessions.

Newly registered users receive the member role. Bootstrap the initial administrator only through a trusted SQL administration session.

## Projects and memberships

Project data is private to project members and global administrators. Non-members receive 404 for private project reads to avoid disclosing project existence. Owner/admin rights are required for project changes and membership administration.

- GET /api/v1/projects?skip=0&limit=20 — list accessible projects.
- POST /api/v1/projects — body { "name": "Launch", "description": "..." }.
- GET /api/v1/projects/{project_id}
- PATCH /api/v1/projects/{project_id} — partial update.
- DELETE /api/v1/projects/{project_id}
- GET /api/v1/projects/{project_id}/members
- POST /api/v1/projects/{project_id}/members — body { "user_id": "...", "role": "member" }.
- DELETE /api/v1/projects/{project_id}/members/{user_id}
- POST /api/v1/projects/{project_id}/transfer-ownership — body { "user_id": "...", "role": "member" }; target must already be a member. The current owner becomes a member.

The API does not allow a second owner to be created through ordinary membership addition. Use the ownership-transfer endpoint instead.

## Project invitations

### Create invitation

POST /api/v1/projects/{project_id}/invitations — project owner/admin.

~~~json
{ "email": "new.member@example.com", "role": "member" }
~~~

Returns an invitation record plus its one-time raw token. The token expires after seven days; only its SHA-256 hash is stored. Transfer the token securely to the intended invitee. Pending invitations cannot duplicate an existing, unexpired invitation for the same project/email.

### List pending invitations

GET /api/v1/projects/{project_id}/invitations?skip=0&limit=50 — owner/admin. Raw tokens are never returned by this endpoint.

### Revoke pending invitation

DELETE /api/v1/projects/{project_id}/invitations/{invitation_id} — owner/admin.

### Accept invitation

POST /api/v1/projects/invitations/accept — authenticated account.

~~~json
{ "token": "<invitation-token>" }
~~~

The account email must match the invitation email. Invitation acceptance is single-use and creates a project membership with the role from the invitation.

Email delivery and registration email verification are not connected. The token must be delivered to the intended person by the project owner over a trusted channel.

## Tasks and comments

All task and comment routes require access to the parent project.

- GET /api/v1/projects/{project_id}/tasks?status=todo&priority=high&assigned_to=UUID&skip=0&limit=20
- POST /api/v1/projects/{project_id}/tasks — body may contain title, description, status, priority, assigned_to, and due_date.
- GET /api/v1/projects/{project_id}/tasks/{task_id}
- PATCH /api/v1/projects/{project_id}/tasks/{task_id} — partial update.
- DELETE /api/v1/projects/{project_id}/tasks/{task_id} — owner/admin.
- GET /api/v1/projects/{project_id}/tasks/{task_id}/comments?skip=0&limit=50
- POST /api/v1/projects/{project_id}/tasks/{task_id}/comments — body { "content": "..." }.
- DELETE /api/v1/projects/{project_id}/tasks/{task_id}/comments/{comment_id} — author, project owner, or admin.

Statuses: todo, in_progress, done. Priorities: low, medium, high, urgent. Assignees must be project members. Task and comment listing is bounded to 100 records per request.

## Project summary and activity

### Summary

GET /api/v1/projects/{project_id}/summary

Returns member count, total/open/completed/overdue task counts, status counts, priority counts, and workload counts grouped by assigned member.

### Activity history

GET /api/v1/projects/{project_id}/activity?skip=0&limit=50

Returns the most recent project-scoped events, including project changes, member changes, task changes, comments, and invitation events. Details contain safe field names and identifiers, not passwords, access tokens, refresh tokens, or invitation tokens.

## Health

- GET /health — process liveness.
- GET /health/ready — executes a database query and returns 503 when the database is unavailable.

## Common status codes

| Code | Meaning |
|---|---|
| 201 | Resource created |
| 204 | Successful operation with no body |
| 400 | Invalid current password or request |
| 401 | Missing/invalid access token or invalid refresh session |
| 403 | Authenticated user lacks the required role or invitation email does not match |
| 404 | Resource missing or project not visible to the current user |
| 409 | Duplicate, expired/reused invitation, or protected admin/ownership conflict |
| 422 | Request validation failure |
| 429 | Rate limit exceeded |
| 503 | Database readiness check failed |
