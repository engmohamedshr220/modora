# Implementation Plan — P0.02 Local Backend Runtime

**Spec** [spec.md](spec.md)\
**Date** 2026-12-22

## Summary

Run Django, PostgreSQL, Redis, and a Celery worker under a local Compose project. Use one locked application image for the web process, the worker and a one-shot migration process. Verify the runtime with a loopback health URL and a command that crosses the application, broker, worker, and shared cache.

## Technical Context

| Area | Planned approach |
| --- | --- |
| Application | Python 3.12, Django 5.2 LTS, DRF per the backend baseline, psycopg 3, redis-py, and Celery with Redis support. Resolve compatible patches during implementation and record the graph in `uv.lock`. [Django database support](https://docs.djangoproject.com/en/5.2/ref/databases/) |
| Build | Use a pinned Python base and uv version, build from the lock without dev dependencies, and run app processes as a non-root user. Build for macOS arm64 through Docker's Linux containers. Use pinned multi-architecture PostgreSQL 17 and Redis 7.4 images and verify the selected tags or digests when implementing. [uv with Docker](https://docs.astral.sh/uv/guides/integration/docker/) |
| Startup | Compose services are `postgres`, `redis`, `migrate`, `web`, and `worker`. Check PostgreSQL readiness over TCP. Gate migration on PostgreSQL health and gate web and worker on migration success and healthy dependencies. Use a bounded Compose startup wait. Validate successful one-shot completion and failure behavior on the actual Compose version. [Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/), [Compose up](https://docs.docker.com/reference/cli/docker/compose/up/) |
| Data and ports | A project-scoped named volume persists PostgreSQL. Keep PostgreSQL and Redis unpublished. Publish the Django development server at `127.0.0.1:${MODORA_WEB_PORT:-8000}`. Use project-scoped network and image names so separate checkouts can coexist with distinct project names and web ports. [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/) |
| Configuration | Track `.env.example` with names and instructions for generating local-only values. Require locally supplied `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` values. Set database and Redis service hosts in Compose. Pass only necessary settings to each service. Keep `.env`, virtual environments, Git metadata and local artifacts out of the image build context. |
| Internal IDs | Set `DEFAULT_AUTO_FIELD` to `django.db.models.BigAutoField`. This is the default for framework and future domain models. Public resources will receive unique opaque UUID identifiers when their owning features implement them. [P0.01 contract conventions](../../docs/contract-conventions.md) |

## Runtime Checks

- **Web** — Use `GET /healthz` for local readiness. Execute a bounded database query and a cache probe that can detect an unavailable Redis service. Return small, generic HTTP 200 or 503 responses. Keep connection details and exception text out of the response. This path belongs to the local runtime and is separate from the product API.
- **Worker** — Configure the Celery app in `modora/celery.py` and the smoke task in `modora/tasks.py`. Use JSON messages and a small local worker concurrency. Use Redis logical databases for broker (0), Django cache (1), and result storage (2). Keep Redis data ephemeral. Use a short result TTL. A bounded worker ping can serve as the Compose worker healthcheck. [Django Redis cache](https://docs.djangoproject.com/en/5.2/topics/cache/), [Celery with Redis](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html)
- **End-to-end smoke** — Run `docker compose exec -T web python -m modora.runtime_smoke`. The caller writes a fresh value with a short TTL under a unique cache key and dispatches only the key. A real worker reads the key and returns the value through the result backend. Verify the returned value, clean up the key and result where possible, and expire queued probes. Budget connection attempts, publish, result wait and cleanup within the 30-second check. Bound retries so an unavailable worker or Redis fails visibly.
- **Acceptance** — Exercise startup from a fresh Compose project, both dependency outages, migration failure, worker-down and worker recovery, missing configuration, loopback-only publication, an occupied port, and persistence after teardown. Use disposable project data for fault injection and a synthetic PostgreSQL marker for persistence. Capture checks in the project ledger. Apply the repo's relevant lint, lock, dependency audit and secret checks.

## Repository Layout

All source paths below describe implementation tasks. The current deliverables are planning documents.

```text
.env.example
.dockerignore
Dockerfile
compose.yaml
pyproject.toml
uv.lock
manage.py
modora/
  __init__.py
  settings.py
  urls.py
  wsgi.py
  health.py
  celery.py
  tasks.py
  runtime_smoke.py
docs/
  development.md
  project-status.md
specs/002-local-runtime/
  spec.md
  plan.md
  tasks.md
  checklists/requirements.md
```

## Engineering Checks

- Keep runtime wiring in the Django project package. Domain apps and migrations are added by the owning product features. Django's bundled migrations provide the initial schema.
- Run PostgreSQL, Redis and the worker in acceptance. Check migrations against real PostgreSQL and execute the task through the real broker and worker.
- Preserve local data through the routine stop procedure. Keep volume removal separate from normal commands and use only disposable volumes for recovery tests.
- P0.02 covers local settings, process supervision and developer diagnostics. The React shell, CI and staging follow the roadmap. Add Beat when a consuming feature needs periodic work.
