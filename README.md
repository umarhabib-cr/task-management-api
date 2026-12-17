# Task Management API

A collaborative project and task management REST API built with **FastAPI**, **SQLAlchemy 2**, and **PostgreSQL**. It supports accounts and roles, private projects, team membership and invitations, task workflows, comments, refresh-token sessions, project activity history, and reporting.

## Highlights

### Identity and security
- JWT access tokens backed by Argon2 password hashing.
- 30-minute access tokens and 30-day opaque refresh tokens.
- Refresh-token rotation with hashed token persistence and replay detection.
- Logout, logout-all, and password change with session revocation.
- Admin user management with safeguards against disabling or demoting the final active administrator.
- IP-based rate limiting, explicit CORS allowlists, security response headers, and production-disabled API documentation.

### Project collaboration
- Project create, read, update, and delete.
- Project owner/member roles and administrator access.
- Member add/remove and controlled ownership transfer.
- Seven-day project invitations with single-use tokens.
- Invitation tokens are stored as SHA-256 hashes and can only be accepted by an authenticated account matching the invited email address.

### Task workflows
- Task create, read, update, and delete.
- Statuses: todo, in_progress, and done.
- Priorities: low, medium, high, and urgent.
- Assignee membership validation and due dates.
- Task comments with author/owner/admin deletion rules.
- Bounded pagination and filters by status, priority, and assignee.

### Activity and reporting
- Project-scoped activity history for project, task, comment, membership, and invitation actions.
- Project summary with member count, task totals, open/completed/overdue counts, status/priority breakdowns, and member workload.
- Liveness and database-readiness endpoints.

### Operations
- PostgreSQL 17, SQLAlchemy 2, Alembic migrations, and Docker Compose.
- Non-root Docker runtime and container health checks.
- GitHub Actions for Ruff, pytest, PostgreSQL migration upgrade/downgrade, and Docker image build.
- Render Blueprint for a hosted API deployment.

## Technology stack

| Layer | Technology |
|---|---|
| Language | Python 3.12 |
| API | FastAPI, Pydantic |
| Database | PostgreSQL 17 |
| ORM / migrations | SQLAlchemy 2, Alembic |
| Authentication | PyJWT, Argon2 (pwdlib) |
| Rate limiting | SlowAPI |
| Tests | pytest, HTTPX |
| Quality | Ruff |
| Containers | Docker, Docker Compose |
| CI | GitHub Actions |
| Deployment template | Render |

## Run locally with Docker

### Requirements
- Git.
- Docker Desktop or Docker Engine with Docker Compose v2.

Clone the repository:

~~~bash
git clone https://github.com/umarhabib-cr/task-management-api.git
cd task-management-api
~~~

Copy the local environment file:

**Windows PowerShell**
~~~powershell
Copy-Item .env.example .env
notepad .env
~~~

**macOS / Linux**
~~~bash
cp .env.example .env
nano .env
~~~

Set a unique POSTGRES_PASSWORD and a random JWT_SECRET_KEY of at least 32 characters. Generate a key with:

~~~bash
openssl rand -hex 32
~~~

Start the stack:

~~~bash
docker compose up --build
~~~

The Compose API waits for PostgreSQL to become healthy, applies Alembic migrations, then starts Uvicorn. PostgreSQL and API ports are bound to localhost.

- API: http://localhost:8000
- Swagger / OpenAPI (Development only): http://localhost:8000/docs
- ReDoc (Development only): http://localhost:8000/redoc
- Liveness: http://localhost:8000/health
- Database readiness: http://localhost:8000/health/ready

Stop the stack without deleting database data:

~~~bash
docker compose down
~~~

docker compose down -v deletes the PostgreSQL data volume. Use it only when you intentionally want to reset local data.

## Run locally with Python

Requirements: Python 3.12+, PostgreSQL 17.

~~~bash
python -m venv .venv
~~~

**Windows PowerShell**
~~~powershell
.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
pip install -e ".[dev]"
alembic upgrade head
uvicorn task_manager.main:app --reload --app-dir src
~~~

**macOS / Linux**
~~~bash
source .venv/bin/activate
cp .env.example .env
pip install -e ".[dev]"
alembic upgrade head
uvicorn task_manager.main:app --reload --app-dir src
~~~

Ensure DATABASE_URL points to the local PostgreSQL database and that the database user can apply migrations.

## Authentication

1. Register with POST /api/v1/auth/register.
2. Log in with POST /api/v1/auth/login using form fields username (email) and password.
3. The response includes access_token, refresh_token, and expires_in.
4. Send the access token in Authorization: Bearer ACCESS_TOKEN.
5. Refresh the session with POST /api/v1/auth/refresh.
6. Revoke the supplied refresh token with POST /api/v1/auth/logout, or all active refresh sessions with POST /api/v1/auth/logout-all.
7. Change a password with POST /api/v1/auth/change-password; this revokes all active refresh sessions.

Refresh tokens are returned only to the authenticating client and stored in the database as SHA-256 hashes. A rotated token cannot be reused; detected replay revokes the account's remaining refresh sessions. Access JWTs remain valid until their expiry and are not individually revocable.

New registrations receive the member role. To bootstrap the first administrator, register that account and promote it once through a trusted SQL session:

~~~sql
UPDATE users SET role = 'admin' WHERE email = 'your-admin-email@example.com';
~~~

After bootstrap, administrators can manage roles and active account status through the admin endpoints. The API prevents deactivating or demoting the final active administrator.

## Project invitations

A project owner or administrator can create an invitation with POST /api/v1/projects/{project_id}/invitations. The response contains a one-time token and a seven-day expiry. Deliver the token to the invited person over a trusted channel. The invited person must register or sign in using the same email address and call POST /api/v1/projects/invitations/accept.

The API does not yet send invitation emails or verify registration email addresses through an email provider. Treat the invitation token as a secret; it is shown only in the create-invitation response and is not returned by the invitation-list endpoint.

## API endpoints

All versioned routes use /api/v1.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /auth/register | Create an account |
| POST | /auth/login | Password login; issue access and refresh tokens |
| POST | /auth/refresh | Rotate a refresh token |
| POST | /auth/logout | Revoke one refresh token |
| POST | /auth/logout-all | Revoke all refresh tokens for the current user |
| POST | /auth/change-password | Change password and revoke refresh sessions |
| GET | /auth/me | Current account |
| GET, PATCH | /admin/users | Admin list users / update role |
| PATCH | /admin/users/{user_id}/status | Admin activate/deactivate user |
| GET, POST | /projects | List / create projects |
| GET, PATCH, DELETE | /projects/{project_id} | Read / update / delete project |
| GET, POST | /projects/{project_id}/members | List / add project members |
| DELETE | /projects/{project_id}/members/{user_id} | Remove a member |
| POST | /projects/{project_id}/transfer-ownership | Transfer ownership to an existing member |
| POST, GET | /projects/{project_id}/invitations | Create / list pending invitations |
| DELETE | /projects/{project_id}/invitations/{invitation_id} | Revoke a pending invitation |
| POST | /projects/invitations/accept | Accept an invitation as the invited account |
| GET | /projects/{project_id}/summary | Project metrics and member workload |
| GET | /projects/{project_id}/activity | Project activity history |
| GET, POST | /projects/{project_id}/tasks | List / create tasks |
| GET, PATCH, DELETE | /projects/{project_id}/tasks/{task_id} | Read / update / delete a task |
| GET, POST | /projects/{project_id}/tasks/{task_id}/comments | List / add comments |
| DELETE | /projects/{project_id}/tasks/{task_id}/comments/{comment_id} | Delete a comment |
| GET | /health | Liveness check |
| GET | /health/ready | Database readiness check |

Task listing accepts status, priority, assigned_to, skip, and limit. Pagination is capped at 100 records per request.

See docs/API_REFERENCE.md for request and response details.

## Database and migrations

- 0001_initial creates the existing five-table account/project/task schema.
- 0002_sessions_collaboration_activity adds refresh-token records, project invitations, and project activity history.

The Development Compose stack runs alembic upgrade head at API startup. For manual environments:

~~~bash
alembic upgrade head
alembic current
~~~

For Render, run migrations separately with a trusted migration connection that has DDL privileges. Keep the runtime database role restricted to normal application DML.

## Tests and quality checks

~~~bash
ruff check src tests migrations
pytest
~~~

GitHub Actions additionally:
- Runs the test suite against an isolated SQLite test database while connecting the readiness check to PostgreSQL.
- Applies all Alembic migrations to PostgreSQL.
- Downgrades to the previous revision and upgrades again.
- Builds the Docker image.

## Deploy to Render

A Render Blueprint is included in render.yaml.

1. Connect the repository to Render and create the service from the Blueprint.
2. Set DATABASE_URL to a PostgreSQL connection URL using the postgresql+psycopg:// driver prefix.
3. Keep the generated JWT_SECRET_KEY; do not use the development secret.
4. Set CORS_ORIGINS to the exact HTTPS origin(s) of your trusted browser clients, comma-separated. Wildcard origins and HTTP origins are rejected in Production.
5. Run alembic upgrade head from a trusted migration environment before directing traffic to a deployment with a new schema revision.
6. Verify /health/ready. Swagger/OpenAPI endpoints are disabled in Production.

Never commit .env or production credentials. The Render Blueprint is a deployment template; it does not configure a custom domain, DNS, external secret manager, database backups, or monitoring.

## Current boundaries

- Email verification, password-reset email, and invitation email delivery are not configured; invitations use owner-delivered single-use tokens.
- There is no frontend dashboard in this repository; it is a documented REST API.
- Access JWTs cannot be revoked individually before expiry; refresh-token sessions can be revoked.
- Audit/activity retention, scheduled notifications, attachments, and time tracking are not included.
- Configure database backups, monitoring, secret rotation, TLS, and operational alerting for a public deployment.
