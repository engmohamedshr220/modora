# Modora Development Guide

## Local backend runtime

Install Docker with Compose. The backend builds its Python environment inside the image. Initial builds require network access.

### Configure and start

Copy the template with `cp .env.example .env` if you do not already have a local configuration. Generate two independent values with `openssl rand -hex 32` and put them in `DJANGO_SECRET_KEY` and `POSTGRES_PASSWORD` in `.env`. Keep the file private with `chmod 600 .env`. The other template values have local defaults.

Run the following from the repository root.

```sh
docker compose config --quiet
docker compose up --build --wait --wait-timeout 300
curl --fail http://127.0.0.1:8000/healthz
docker compose exec -T web python manage.py migrate --check
docker compose exec -T web python -m modora.runtime_smoke
docker compose ps
```

The web health response checks PostgreSQL and the shared cache. The smoke command sends a fresh probe to the separate worker and waits up to 30 seconds. Change `MODORA_WEB_PORT` in `.env` if port 8000 is occupied and use that port in the health URL. Set `COMPOSE_PROJECT_NAME` to a unique name when running multiple copies, and choose a different web port for each.

Run one Celery Beat scheduler per stack. It queues periodic work such as expired capacity holds, appointment notifications, and webhook retries. The separate worker executes those tasks.

The image is built from `uv.lock`. Run `docker compose up --build --wait --wait-timeout 300` after changing Python code or dependencies. When dependencies change, update the lock with `uv lock` using uv 0.10.0.

### Stop and recover

```sh
docker compose logs --tail=100 migrate web worker beat
docker compose logs --tail=100 postgres redis
docker compose down
docker compose up --wait --wait-timeout 300
```

Ordinary teardown preserves the project’s PostgreSQL volume. Reuse the same project name on restart. If startup fails, check the failed service with `docker compose ps -a` and inspect its logs. A missing secret is reported by name during configuration. For a port bind error, change `MODORA_WEB_PORT` and start again. For a 503 health response, check PostgreSQL and Redis health and restore the failed service. A failed migration blocks both web and worker.

### Verify persistence in a disposable project

Choose an unused project name and web port. The example assumes the template database name and user.

```sh
export COMPOSE_PROJECT_NAME=modora-persistence-check
export MODORA_WEB_PORT=18080
docker compose up --build --wait --wait-timeout 300
docker compose exec -T postgres psql -U modora -d modora -c "CREATE TABLE runtime_marker (value text); INSERT INTO runtime_marker VALUES ('synthetic');"
docker compose down
docker compose up --wait --wait-timeout 300
docker compose exec -T postgres psql -U modora -d modora -c "SELECT value FROM runtime_marker;"
docker compose exec -T postgres psql -U modora -d modora -c "DROP TABLE runtime_marker;"
docker compose down
unset COMPOSE_PROJECT_NAME MODORA_WEB_PORT
```

The query should return `synthetic`. The disposable project’s empty volume remains after teardown.

## Local frontend

Install the Node.js 24 patch recorded in `frontend/.nvmrc` with your version manager. With nvm, run `nvm install` and `nvm use` from `frontend/`. Use the npm bundled with Node. Initial dependency and Chromium downloads require network access.

From the repository root, run

```sh
cd frontend
npm ci
npm run dev
```

Open `http://127.0.0.1:5173/`. The shell works with the backend stopped and needs no credentials. Stop the server with Ctrl+C. If the port is occupied, use `npm run dev -- --port 5174` and open the new address. Both dev and preview bind to loopback and reject occupied ports. Language preferences belong to each browser origin, so changing the port starts a separate preference.

Build and run the five checks from `frontend/`

```sh
npx playwright install chromium
npm run format:check
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

The browser suite starts a strict-port preview at `127.0.0.1:4174` against `dist/`. Free that port if startup fails and rebuild after changing source before rerunning the suite. For a manual review, run `npm run preview` and open `http://127.0.0.1:4173/`. Use `npm run preview -- --port 4175` if needed. If dependency installation fails, check the Node version and rerun `npm ci` from `frontend/`.

### Frontend conventions

- Keep translated copy in typed catalogs keyed by purpose. Supply both Arabic and English entries. Mark text in another known language with its own `lang` and isolate mixed-direction values with `bdi` or an appropriate `dir`.
- Derive document `lang` and `dir` from the active locale. Use CSS logical spacing and alignment properties and keep DOM order meaningful in both directions.
- Format dates with the active locale and the supplied explicit time zone. Apply a supplied calendar when required. Format monetary values with the supplied ISO 4217 currency and preserve the API decimal precision. Keep arithmetic in the owning service.
- Send the active locale in `Accept-Language` for shared API calls where appropriate. Map stable Problem Details `code` values to local messages, use a localized generic fallback for unknown codes, and retain the request identifier for diagnostics. See [contract conventions](contract-conventions.md#7-errors).

## Daily Commands

| Task | Command |
| --- | --- |
| Run all quality gates | `pre-commit run --all-files` |
| Python lint / format check | `ruff check .` / `ruff format --check .` |
| Secret scan (working tree) | `gitleaks detect --no-git --source . --redact` |
| Shell script lint | `shellcheck .agents/scripts/pre-tool-safety-guard.sh` |
| Dockerfile lint | `hadolint <Dockerfile>` |
| Python dependency audit | `uv run pip-audit --local` |
| Run tests (compact) | `rtk pytest` (use `pytest -vv <path>` for full failure traces) |
| Targeted search | `rg -n <pattern>` / `fd <name>` / `jq <filter>` |

## Token-Optimized Workflow

1. Check status/diffs with `rtk git status` and `rtk git diff`.
2. Locate files with `fd` and search with `rg` (respects `.rgignore`).
3. Once application code is added, build/update the graph with `code-review-graph` MCP and inspect impact radii before editing or reviewing.
4. Load only the relevant skill in `.agents/skills/`.
5. Switch to unfiltered output whenever debugging failures.

## Phase 0 Scaffolding Checklist

- [x] Confirm Python dependency lockfile with Django, DRF, psycopg, Redis, Celery.
- [x] Configure PostgreSQL & Redis local services via Docker Compose (`.env.example` without secrets).
- [ ] Scaffold `apps/identity`, `apps/workspaces`, and core RBAC/entitlements.
- [x] Scaffold `frontend/` with React, TypeScript, Vite, React Query, ESLint, Prettier, and `tsc --noEmit`.
- [ ] Obtain official XCash & Easy Cash API documentation before implementing payment adapters.

## P0.04 verification prerequisites

A clean candidate must include the P0.02 `compose.yaml`, `Dockerfile`, `manage.py`, `modora/`, `pyproject.toml`, `uv.lock`, and ignore files, plus the P0.03 `frontend/` source, configuration and package lock. Local dependency directories, build output and private environment files are excluded. The existing Git index must be preserved when preparing the candidate.

Hosted acceptance requires an authorized canonical GitHub repository with Actions enabled and permission to configure strict protection for `main`. This checkout has no remote. Private staging requires a local Docker workstation, Docker access, GitHub CLI read access to that repository and a private reviewer password file outside the checkout.

Use Python 3.12.12 and uv 0.10.0 in the image, Node from `frontend/.nvmrc` with its bundled npm, Docker Engine 28 or newer and Compose 2.24.4 or newer. CI uses Ubuntu hosted runners and full commit pins for actions. Select lint and audit tool versions in the workflow; Python development tools are locked by `uv.lock`. GitHub CLI is used for read-only run evidence. Local inventory on 2026-12-22 found Engine 29.9.3, Compose 5.7.1, uv 0.10.0, gh 2.106.0, ShellCheck 0.12.0, Hadolint 2.17.0 and Gitleaks 8.30.1. The local default Node is 26.15.1; select the version in `frontend/.nvmrc` for acceptance.

## P0.04 CI and isolated staging

### Reproduce the merge gate

From the repository root, run

```sh
bash scripts/verify-backend.sh
python3 scripts/exercise-backend.py
shellcheck -x scripts/*.sh
hadolint Dockerfile deploy/staging/Dockerfile
gitleaks detect --no-git --source . --redact
uv export --locked --all-groups --no-emit-project --output-file /tmp/modora-requirements.txt
uv run --locked --all-groups pip-audit --disable-pip --no-deps -r /tmp/modora-requirements.txt
```

Select the Node version in `frontend/.nvmrc`, then run the frontend checks above. The backend script generates credentials and a unique Compose project. It checks migrations and transaction behavior on PostgreSQL and verifies web and worker health. It removes its containers, network and volumes on exit. Use the exercise script only on a local Docker engine. It makes temporary copies to inject failures and interrupt one of two isolated projects.

The workflow runs on pull requests to `main` and pushes to `main`. Require the GitHub Actions check named `P0.04 required` with strict up-to-date checks and PR review in the authorized repository. Protect workflow changes through review. Inspect the backend and frontend job steps for failures. The workflow has read-only repository permissions and does not deploy. Record the run URL, SHA and attempt in the [project ledger](project-status.md).

### Recover an interrupted local verification

A hard kill can leave resources behind. The script prints the cleanup command and state path on cleanup failure. For a hard kill, locate the private `modora-ci.*` directory in the system temporary directory and inspect its `identity` file for the project ID. Keep its `env` file private. Run

```sh
bash scripts/verify-backend.sh --cleanup "$owned_state_directory"
```

The command checks the local engine and resource ownership before removing that project. Avoid global Docker prune commands. Hosted runners also discard their VM after a forced stop.

### Rehearse private staging

Use an authorized workstation with Docker Engine 28+, Compose 2.24.4+, GitHub CLI read access and the pinned Node version. Host access and Docker permissions control operator access. Configure `~/.config/modora/staging.json` as a private file owned by the operator, with mode 600, containing the trusted canonical repository identifier in the `repository` field. Authenticate `gh` for GitHub. Keep the config and reviewer file outside the checkout.

Prepare a private htpasswd file for authorized reviewers using a supported password hash. For example, `htpasswd -B -c "$reviewers_file" "$reviewer_user"` prompts for the password. Set mode 600. The rehearsal prompts for the reviewer username and password for the browser check. A protected environment may supply `MODORA_REVIEWER_USER` and `MODORA_REVIEWER_PASSWORD`. Avoid shell history and shared logs.

```sh
bash scripts/staging.sh rehearse --revision "$candidate_sha" \
  --ci-run "$ci_run_id" --reviewers-file "$reviewers_file" --port "$staging_port"
bash scripts/staging.sh down --project "$staging_project_id"
```

Supply a full lowercase SHA and a completed successful push-to-main run ID. The launcher validates the canonical workflow, run attempt and revision, fetches the canonical main history, and exports the tracked source. Only the authenticated Nginx shell binds to loopback. Reviewers need the chosen URL and credentials through an authorized private channel. Rehearsal evidence and ownership records are stored under `~/.local/state/modora/staging/`. Failed rehearsals stop their owned project. A successful rehearsal stays running until `down`. If interrupted, use its project ID from the private state directory to retry `down` on the same Docker engine. Record the redacted evidence and run URL in the ledger.

For local diagnostic coverage without a canonical run, execute `python3 scripts/verify-staging-local.py` with the pinned Node version and installed frontend dependencies. It creates and removes a synthetic local stack and tests rejection of unsafe configuration, migration failure, smoke checks and browser authentication. Canonical admission and hosted branch protection still require authorized acceptance.

The workflow pins checkout 4.2.2, setup-node 4.4.0, setup-python 5.6.0 and setup-uv 6.0.1 by commit SHA. Infrastructure lint uses Hadolint 2.12.0, ShellCheck 0.10.0 and Gitleaks 8.24.3 container images. Ruff and pip-audit are selected by the Python lockfile.

To repeat a previously passing revision, supply its full SHA and matching successful main run ID to a new `rehearse` invocation. The launcher creates a fresh project. Stop the prior rehearsal first if reusing its port.

## Local account registration

Registration is disabled until a sender and a code encryption key are configured.
Enabled environments require `REGISTRATION_MAIL_ENABLED=1`, `EMAIL_HOST`,
`REGISTRATION_FROM_EMAIL` and `REGISTRATION_CODE_KEY` on web and worker.
The local override supplies the Mailpit sender settings.
For a disposable local rehearsal, use the local Docker context and a unique project.
Create a private environment file outside the checkout:

```sh
reg_dir=$(mktemp -d)
reg_project="modora-reg-$(openssl rand -hex 12)"
(
  umask 077
  {
    printf 'DJANGO_SECRET_KEY=%s\n' "$(openssl rand -hex 32)"
    printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)"
    printf 'REGISTRATION_CODE_KEY=%s\n' "$(python3 -c 'import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')"
    printf 'POSTGRES_DB=modora\nPOSTGRES_USER=modora\n'
    printf 'MODORA_WEB_PORT=18000\nMODORA_MAILPIT_PORT=18025\n'
    printf 'REGISTRATION_ORIGIN=http://127.0.0.1:5173\n'
  } > "$reg_dir/env"
)
docker compose --env-file "$reg_dir/env" -p "$reg_project" -f compose.yaml -f compose.registration.yaml up -d --build --wait
```

Choose unused loopback ports. Start Vite with `MODORA_WEB_PORT=18000 npm run dev`
from `frontend/`. Open `http://127.0.0.1:5173/register` and read synthetic
verification mail at `http://127.0.0.1:18025`. The SMTP listener is internal.
The override runs one embedded Beat scheduler in the worker. Use one scheduler
per enabled environment.

After the rehearsal, stop only the project you created:

```sh
docker compose --env-file "$reg_dir/env" -p "$reg_project" -f compose.yaml -f compose.registration.yaml down --volumes
rm "$reg_dir/env"
rmdir "$reg_dir"
```

The pilot limits are configured in `REGISTRATION_LIMITS`: request and resend
allow 12 per source and 3 per address per hour per operation, with combined
limits of 20 per source and 5 per address per hour, one send per address per
minute and 60 sends per minute globally. Completion allows 40 per source and
10 per address per 15 minutes and 60 globally per minute. Redis failure stops
admission. Staging leaves mail disabled and returns 503 after reviewer access.

Codes expire after 15 minutes. Delivery uses a 30 second lease, a 5 second SMTP
timeout and up to three attempts, with delays of 15 and 45 seconds. The periodic
sweep recovers missed wakeups and clears expired ciphertext in batches.
Challenge records are removed one hour after expiry or consumption. Supply the
same private Fernet key to web and worker; keep it outside source control.
Changing the key invalidates outstanding challenges. Revert application code
while retaining the additive identity tables if rolling back a used deployment.
Review a separate data plan before reversing the migration.

For the live browser and mailbox acceptance walkthrough, install the frontend
dependencies and Chromium, select the pinned Node version, then run
`python3 scripts/verify-registration-local.py`. It creates an owned local
Compose project and removes it after checking the browser, mail and account counts.

## Local account sessions

Platform sessions require HTTPS by default. For the local browser proxy only,
set `PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP=1` and set `REGISTRATION_ORIGIN` to
the browser's exact HTTP origin on `localhost`, `127.0.0.1` or `[::1]`.
Keep the flag disabled for HTTPS deployments. The private staging overlay
opts in for its loopback listener and retains reviewer authentication.

The existing registration override runs Beat in its worker. Run one Beat
scheduler per environment to deliver the hourly bounded session cleanup.
Access expires on the server even when cleanup is delayed.

With the pinned Node version, frontend dependencies, Chromium and local Docker
available, run the disposable acceptance walkthrough from the repository root.

```sh
python3 scripts/verify-registration-local.py --sessions
python3 scripts/verify-staging-local.py
```

The first command verifies signed-out registration before exercising sign-in,
continuation and revocation with synthetic accounts. Omit `--sessions` for
registration-only acceptance. The staging command checks the private proxy.
Both commands remove their owned local resources. Hosted acceptance and
production TLS verification remain subject to the delivery gate.

## Local account recovery

Recovery uses the registration Fernet key and mail configuration. Set
`PLATFORM_RECOVERY_REPORT_TO` to a validated support mailbox on both web and
worker. The local registration overlay supplies the synthetic
`support@modora.test` address. Hosted delivery requires an authorized support
mailbox and mail configuration.

Request and resend share Redis budgets of 12 per source and 4 per canonical
address per hour, 1 per address per minute, and 45 globally per minute.
Completion permits 20 per source and 5 per address per 15 minutes, and 40
globally per minute. Redis loss stops recovery. Beat sweeps every 15 seconds
with a 14-second task expiry. Delivery uses a 30-second lease, up to three
claims and 15- and 45-second retry delays. Codes expire after 15 minutes,
notices after 24 hours, and records are removed one hour after their deadline.

Run the local acceptance checks with the pinned Node version and Chromium.

```sh
bash scripts/verify-backend.sh
python3 scripts/verify-registration-local.py --recovery
python3 scripts/verify-registration-local.py --sessions
python3 scripts/verify-staging-local.py
```

The recovery walkthrough uses synthetic accounts and Mailpit. It verifies
localized resets, replacement, session revocation and the unaffected account.
The staging probe checks reviewer access and CSRF protection. Each harness
removes its owned local resources.
