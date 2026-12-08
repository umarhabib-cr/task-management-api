# Task Management API

A collaborative task and project management REST API built with **FastAPI**, **SQLAlchemy 2**, and **PostgreSQL**.

## Features

- JWT authentication with Argon2 password hashing
- Admin/member user roles
- Project owner/member permissions and membership management
- Project, task, and comment endpoints
- Task status, priority, and assignee filters
- Bounded offset pagination
- Request rate limiting and configurable CORS
- Alembic migrations
- Docker / Docker Compose
- OpenAPI / Swagger documentation
- GitHub Actions lint and test workflow
- Render deployment blueprint

## Stack

- Python 3.12+
- FastAPI + Pydantic
- PostgreSQL 17 + SQLAlchemy 2 + psycopg 3
- Alembic
- PyJWT + pwdlib/Argon2
- pytest + HTTPX + Ruff

## Run locally

### Option A: Docker Compose

```bash
cp .env.example .env
docker compose build
docker compose run --rm api alembic upgrade head
docker compose up
```

The Compose file starts a local PostgreSQL database. Apply the schema once with `docker compose run --rm api alembic upgrade head`, then start the API with `docker compose up --build`.

### Option B: Local Python

Create and activate a virtual environment, then install the project:

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -e ".[dev]"
cp .env.example .env
```

Make sure PostgreSQL is running and `DATABASE_URL` points to it. Then:

```bash
alembic upgrade head
uvicorn task_manager.main:app --reload --app-dir src
```

- API: http://localhost:8000
- Swagger: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- Health: http://localhost:8000/health

## Environment

| Variable | Purpose |
|---|---|
| `APP_NAME` | API title |
| `ENVIRONMENT` | Set to `production` on Render |
| `DATABASE_URL` | PostgreSQL URL using `postgresql+psycopg://` |
| `JWT_SECRET_KEY` | Random secret; at least 32 characters in production |
| `JWT_ALGORITHM` | JWT signing algorithm (default HS256) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime |
| `CORS_ORIGINS` | Comma-separated allowed browser origins; use your frontend origin in production |
| `RATE_LIMIT_PER_MINUTE` | Default per-client request limit |

Never commit `.env` or production credentials. The production settings validator rejects the development JWT secret and non-PostgreSQL database URLs.

## Authentication

1. Register with `POST /api/v1/auth/register`.
2. Log in with `POST /api/v1/auth/login` using form fields `username` (your email) and `password`.
3. Send the returned token in `Authorization: Bearer <access_token>`.
4. Use `GET /api/v1/auth/me` to inspect the current account.

New registrations always receive the `member` role. To bootstrap the first administrator, register that account and promote it once through the Neon SQL editor:

```sql
UPDATE users SET role = 'admin' WHERE email = 'your-admin-email@example.com';
```

After that, administrators can list users and update roles through the admin endpoints.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/auth/register` | Register |
| POST | `/api/v1/auth/login` | Get JWT |
| GET | `/api/v1/auth/me` | Current user |
| GET, POST | `/api/v1/projects` | List / create projects |
| GET, PATCH, DELETE | `/api/v1/projects/{project_id}` | Read / update / delete project |
| GET, POST | `/api/v1/projects/{project_id}/members` | List / add members |
| DELETE | `/api/v1/projects/{project_id}/members/{user_id}` | Remove a member |
| GET, POST | `/api/v1/projects/{project_id}/tasks` | List / create tasks |
| GET, PATCH, DELETE | `/api/v1/projects/{project_id}/tasks/{task_id}` | Read / update / delete task |
| GET, POST | `/api/v1/projects/{project_id}/tasks/{task_id}/comments` | List / add comments |
| DELETE | `/api/v1/projects/{project_id}/tasks/{task_id}/comments/{comment_id}` | Delete comment |
| GET | `/api/v1/admin/users` | Admin: list users |
| PATCH | `/api/v1/admin/users/{user_id}/role` | Admin: change user role |

Task listing supports `status`, `priority`, `assigned_to`, `skip`, and `limit` query parameters. Pagination limits are capped at 100.

## Authorization rules

- Every project is created with the creator as its owner.
- Project members can access that project's tasks and comments.
- Only project owners and administrators can update/delete projects or manage memberships.
- Only project owners and administrators can delete tasks.
- Comment authors, project owners, and administrators can delete a comment.
- Assignees must already be members of the project.
- Administrators can access all projects and manage user roles.

## Database and migrations

The initial Alembic revision is `0001_initial`. The existing Neon project was provisioned with the same five-table schema and marked at this baseline revision. Future schema changes should be made in new Alembic revisions and applied with `alembic upgrade head` from a trusted migration environment. The Render runtime role is deliberately restricted to DML and cannot alter the schema.

## Deploy to Render

A Render Blueprint is included in `render.yaml`.

1. Connect the GitHub repository to Render and create the service from the Blueprint.
2. Set `DATABASE_URL` to the Neon connection string using the SQLAlchemy driver prefix `postgresql+psycopg://`.
3. Keep the generated `JWT_SECRET_KEY`; do not reuse the development secret.
4. Set `CORS_ORIGINS` to the exact frontend origin(s), separated by commas.
5. Deploy. The service starts Uvicorn using the restricted runtime role. The existing Neon schema is already stamped at the baseline revision. Run future Alembic migrations separately using a trusted migration connection with DDL privileges; do not grant schema-owner privileges to the runtime role.
6. Verify the Render health endpoint and `/docs`.

The Neon runtime role is `task_management_api`, scoped to read/write access on the `task_management` database's `public` schema. Use that role for the Render connection rather than the database owner.

## Tests and CI

```bash
ruff check src tests
pytest
```

GitHub Actions runs dependency installation, Ruff, and pytest on pushes and pull requests to `main`.
