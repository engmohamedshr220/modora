# Research — P0.04 CI, Migrations, and Isolated Staging

## CI revision and merge enforcement

**Decision** Use GitHub-hosted jobs on PRs targeting `main` and on pushes to `main`. Check out the event SHA explicitly and compare it with `HEAD`. Require a stable aggregate job for protected-branch merges and give it a strict equality check on each required job result.

**Rationale** GitHub uses the PR test-merge commit as the event SHA. The eventual `main` commit gets its own run, which provides a stable source for staging. GitHub can treat a skipped job as a passing required check. An always-evaluated job with explicit success checks ensures an upstream skip cannot satisfy this feature's gate. Read-only, ephemeral PR runs need no deployment credentials.

**Alternatives considered** Testing PR head alone would omit interactions with the target branch. A merge queue would require an additional event and is outside the baseline. A privileged workflow on PR-originated inputs expands access without helping the required checks.

[PR event semantics](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request) · [Required status checks](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks) · [Secure workflow use](https://docs.github.com/en/actions/reference/security/secure-use)

## Test database lifecycle

**Decision** Use a generated Compose project, owned PostgreSQL volume and generated credentials for each CI attempt or local verification. Keep database and broker services on the project network. Use a distinct test build target and run checks on a fresh database for each attempt.

**Rationale** P0.02 already pins the right services and provides a health endpoint and broker probe. Reusing those services lets contributors run the same checks locally. Compose combines some inherited values, so the overlay explicitly clears the base published web port. Scoped teardown preserves concurrent projects. Hosted runners dispose of their VM even when a hard stop interrupts normal cleanup.

**Alternatives considered** A shared test instance would require separate lifecycle and credential controls on the host. Test containers defined exclusively in the GitHub workflow would duplicate setup for local reproduction. SQLite cannot verify the project's transaction and migration behavior on PostgreSQL.

[Compose project names](https://docs.docker.com/compose/how-tos/project-name/) · [Compose merge rules](https://docs.docker.com/reference/compose-file/merge/#reset-value) · [Compose down](https://docs.docker.com/reference/cli/docker/compose/down/) · [GitHub-hosted runners](https://docs.github.com/en/actions/concepts/runners/github-hosted-runners)

## Migration and transaction checks

**Decision** Verify model drift and the committed migration graph on the fresh application database. Use a test-only two-version fixture app for the upgrade rehearsal. Use a Django `TransactionTestCase` with an independently opened psycopg connection for the commit and rollback checks.

**Rationale** The baseline has Django's built-in migrations and no product migration sequence. The fixture gives a minimal prior schema, synthetic row and forward migration without adding a product model. Opening the reader on the actual test database and asserting distinct PostgreSQL backend IDs verifies real cross-connection visibility. The database used by the regular smoke remains separate from Django's test database.

**Alternatives considered** A production-domain model would invent requirements for a later feature. Checking only for pending migrations would miss an unsaved model change and data-preservation regressions. A Django `TestCase` would wrap test code in transactions and obscure the visibility being verified.

[Django migration commands](https://docs.djangoproject.com/en/5.2/ref/django-admin/#makemigrations) · [Historical models](https://docs.djangoproject.com/en/5.2/topics/migrations/#historical-models) · [Django transaction tests](https://docs.djangoproject.com/en/5.2/topics/testing/tools/#transactiontestcase)

## Staging target and access

**Decision** Run a short-lived rehearsal on an authorized Docker workstation. Gate operator actions through host access and Docker permissions. Publish an authenticated static Nginx listener on loopback. Keep app services and data stores unbound and require the user to grant reviewer access to the private shell.

**Rationale** This target rehearses the actual built frontend, migrations and worker with separate credentials and data. Loopback limits network exposure, while HTTP authentication checks reviewer access even for local requests. Pin an Engine version that supports documented loopback isolation, explicitly clear inherited port bindings and verify the resulting configuration. Give Playwright HTTP credentials scoped to the precise staging origin.

**Alternatives considered** A publicly hosted staging environment would need an approved host and network access policy. Loopback by itself would permit other local users to open the shell. A source-dev server would exercise source code instead of the built shell.

[Docker port publishing](https://docs.docker.com/engine/network/port-publishing/) · [Nginx authentication](https://nginx.org/en/docs/http/ngx_http_auth_basic_module.html) · [Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/) · [Playwright HTTP credentials](https://playwright.dev/docs/api/class-testoptions#test-options-http-credentials)

## Candidate handoff and remaining prerequisites

**Decision** Query the canonical repository's named CI workflow run and verify a successful completed push on `main` for the supplied full SHA. Record the run ID and attempt. Build from that commit's tracked source, using the existing dependency locks.

**Rationale** The spec requires the same source revision. A fresh build from the exact commit avoids adding an artifact registry and promotion scheme. The authorization boundary for staging stays with the operator. CI access is limited to reading verification evidence.

**Alternatives considered** A mutable branch or tag cannot establish the revision at rehearsal time. Transferring immutable build artifacts is a future option if byte-for-byte promotion becomes a requirement.

**Execution prerequisites** This checkout has no Git remote. A compatible, authorized canonical GitHub repository and branch settings are required to prove hosted merge enforcement. An authorized local Docker workstation and separate reviewer credentials are required to prove staging. These prerequisites are independent of the ability to implement and test the repository changes locally.

[Workflow run metadata](https://docs.github.com/en/rest/actions/workflow-runs#get-a-workflow-run) · [Git archive](https://git-scm.com/docs/git-archive)
