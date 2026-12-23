# Acceptance Walkthrough — P0.04

This walkthrough is for the implementation produced by [tasks.md](tasks.md). Planned commands below refer to files or options created by those tasks.

## 1. Prove clean-checkout CI (SC-001)

1. Start from a clean checkout containing the P0.02 backend, P0.03 shell and P0.04 changes. Use the versions specified in the repo. For local checks, use a local Docker engine and avoid importing developer `.env` files.
2. Run the backend and frontend checks.

   ```bash
   bash scripts/verify-backend.sh
   cd frontend
   npm ci
   npx playwright install --with-deps chromium
   npm run format:check
   npm run lint
   npm run typecheck
   npm run build
   npm run test:e2e
   ```

3. On the authorized GitHub repository, confirm one PR attempt checks the expected test-merge SHA and reports both jobs and `P0.04 required` as successful. Check the Dockerfile and shell lint, secret scan and dependency audit results with the run.
4. In disposable test PRs, force a required job failure and cancel an in-progress required run. Verify both block merging under the repository rule and identify the check at issue. Check that an older successful result cannot satisfy the current proposed revision. Confirm a successful post-merge `main` run records the actual committed SHA.

## 2. Prove the migration and isolation paths (SC-002 and SC-003)

1. Run the backend verification from a clean checkout and inspect the fresh migration, model consistency, synthetic upgrade, migration rerun, transaction commit, rollback and worker outcomes. The second reader must be a distinct PostgreSQL session.
2. Repeat on disposable checkouts with a test-only model change missing a migration, and separately with a fixture migration that fails. Confirm that each fails at the expected step. Use an unavailable test database to check the connection failure path.
3. Run two disposable backend verifications concurrently and insert different synthetic markers into their respective test instances. Inspect resource labels and observe that each reads only its own marker. Interrupt one while both have allocated resources and check that its project is removed while the peer retains its marker. Confirm zero leftovers for the successful, failed and interrupted projects.

## 3. Rehearse private staging (SC-004)

1. On an authorized workstation, confirm the Docker context is local and the canonical GitHub repository is configured. Prepare a private reviewer hash file and separate staging reviewer credentials. Select a completed CI run from `main` with a passing result and its exact SHA.
2. Run the rehearsal with shell variables referring to the approved inputs.

   ```bash
   bash scripts/staging.sh rehearse --revision "$candidate_sha" \
     --ci-run "$ci_run_id" --reviewers-file "$reviewers_file" --port "$staging_port"
   ```

3. Check the reported revision, run attempt, migration outcome, backend health, completed worker probe and English–Arabic–English browser smoke against the reported loopback origin. Inspect published ports. Confirm requests without reviewer credentials to the root and static assets get 401. Confirm an account without authorized operator access cannot start the rehearsal.
4. From disposable inputs, confirm the rehearsal fails for a mismatched CI run, a missing reviewer file, configuration directed at another environment, a migration failure and a failed browser smoke. Verify each records its failure and withholds readiness, and a failed candidate stops serving.
5. Stop the successful rehearsal using its reported project ID.

   ```bash
   bash scripts/staging.sh down --project "$staging_project_id"
   ```

## Record evidence

Add the date, environment, revision, CI run URL and attempt, command or exercise, observed result and remaining limitations to [project status](../../docs/project-status.md). Hosted merge enforcement requires the authorized GitHub repository. Staging acceptance requires a genuine passing canonical run and authorized staging access. Use local runs as partial evidence until those conditions are met.

## CI and staging negative cases

| Exercise | Expected outcome |
| --- | --- |
| Both required dependencies succeed | Aggregate exits zero for the same revision. |
| Failed, cancelled, skipped or missing dependency | Aggregate exits nonzero and reports each dependency result. |
| Passing result for an older SHA | GitHub requires the current revision. Staging rejects the SHA mismatch. |
| Wrong workflow, repository, event, branch or attempt | Admission fails before allocating resources. |
| Missing private operator configuration or unreadable reviewer file | Rehearsal fails before startup. Host and Docker permissions control operator access. |
| External database, unexpected mount or non-loopback listener | Effective configuration is rejected before startup. |
| Failed migration | Web, worker and shell remain stopped. Owned resources are removed. |
| Failed smoke check | Readiness is withheld and owned resources are removed. |
| Missing reviewer credentials | Rehearsal cannot begin. Unauthenticated shell and asset requests receive 401. |

Run `python3 scripts/exercise-backend.py` for disposable drift, migration, unavailable database and overlapping-run exercises. Run `python3 scripts/verify-staging-local.py` with the pinned Node version for a temporary local staging stack using synthetic credentials. Set `MODORA_LOCAL_TEST_PORT` to an available loopback port if 19876 is occupied. This diagnostic does not establish canonical CI admission or operator authorization evidence.
