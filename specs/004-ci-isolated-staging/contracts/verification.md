# Operational Contract — P0.04 Verification and Staging

## Required CI result

| Input or state | Contract |
| --- | --- |
| Trigger | `pull_request` targeting `main` and `push` to `main`. The checkout must equal the event SHA. |
| Jobs | Required dependencies are `backend` and `frontend`. `P0.04 required` is the stable name configured in GitHub. |
| Passing result | Both dependency results equal `success`. The job identifies each non-success result. A missing, failed or cancelled required result cannot allow the tested revision to merge. |
| Run evidence | Record repository, revision, event type, run ID and attempt, step outcomes and runtime versions in the run summary or logs. Keep secrets, rendered environment values and authenticated browser artifacts out of evidence. |

## Local backend verification

`bash scripts/verify-backend.sh` runs from the repository root against an invocation-owned Compose project and generated test configuration. The same command runs in the hosted backend job. It exits zero after required backend checks and normal cleanup. A failing check or cleanup returns nonzero and identifies the failed step. Invocation state enables one narrowly scoped retry of cleanup if the check was interrupted. Cleanup must verify the project and engine ownership from that state before operating.

The database service is available only to the project's services. Normal exit and handled signals remove the invocation's containers, networks, volumes and generated credentials. Local hard stop recovery uses the owned project record. GitHub-hosted forced cancellation also relies on runner disposal.

## Private staging rehearsal

`bash scripts/staging.sh rehearse --revision REV --ci-run ID --reviewers-file PATH --port PORT`

- `REV` is the full GitHub commit SHA. `ID` is the positive numeric run ID for the approved CI workflow. The canonical repository, trusted workflow identity, local Docker engine and private state location come from operator-controlled settings.
- `PATH` is a private reviewer password hash file. Mount it read-only and allow access only to the staging ingress. Read the staging smoke reviewer's credentials through a private prompt or protected input. Command arguments, logs, browser artifacts and evidence contain no plaintext credentials.
- `PORT` is an available loopback TCP port. The HTTP base URL is exactly `http://127.0.0.1:PORT`. A request without valid reviewer credentials to the shell or its assets receives 401. Internal health and worker checks use their existing interfaces inside the project.
- The command validates the run's status, event, repository, workflow, branch, attempt and exact SHA before using the candidate. An incomplete, mismatched, or non-successful run fails admission. Verify the Compose project and target before starting services.
- On success, exit zero and record the project ID, revision, CI run and attempt, migration result, each smoke result and readiness. On failure, exit nonzero, record a safe failure step and stop the failed candidate if startup began. Cleanup errors are visible and the rehearsal remains failed.

`bash scripts/staging.sh down --project PROJECT_ID`

Stop and remove only a rehearsal owned by the invoking operator and associated with the recorded Docker engine. Reject unknown, stale or mismatched project ownership before teardown. Teardown is repeatable for an already-cleaned rehearsal and preserves its evidence record. Other Compose projects remain available.
