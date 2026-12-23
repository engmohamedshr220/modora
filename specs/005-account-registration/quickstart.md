# Acceptance Quickstart — P1.01 Account Registration

Follow this walkthrough after the implementation tasks provide the new registration route, local mail override and test suites. Use a disposable loopback project on the local Docker engine, generated credentials and synthetic addresses. The baseline [development guide](../../docs/development.md) describes the pinned tool versions and staging authorization.

## Automated checks

From the repository root run `bash scripts/verify-backend.sh`. It builds the candidate, provisions and removes its owned PostgreSQL and Redis instances, checks migrations and runs the identity suites. Confirm the suite includes the prior-auth-schema upgrade, first-issue and completion races, rollback, delivery leases, shared budgets across independent processes and fail-closed behavior. Check the redacted service and proxy output for secrets.

Run the frontend checks from `frontend/`.

```sh
npm ci
npx playwright install chromium
npm run format:check
npm run lint
npm run typecheck
npm run build
npm run test:e2e
```

Frontend CI runs browser tests with synthetic API fixtures. Keep their result separate from live mail and datastore evidence.

## Live browser and mailbox walkthrough

1. Confirm the Compose target is a local engine. Create a unique `modora-reg-*` Compose project and private env file outside the checkout using the implemented [development guide](../../docs/development.md). Set unique loopback web and Mailpit UI ports, the Vite origin, and freshly generated DB, Django and registration secrets. Start `compose.yaml` with `compose.registration.yaml` via explicit `-p` and `--env-file`. The SMTP service stays inside the project network. Start Vite with the same `MODORA_WEB_PORT` as the project.
2. Open `/register` through Vite. Complete registration using fresh synthetic addresses for English and Arabic at 320 and 1280 CSS pixels. Request a code, read it in the loopback Mailpit UI and submit it with a newly generated test password. Verify mirrored direction, keyboard operation, email language, visible confirmation and one verified account per address. Verify no session cookie, new session row or workspace side effect. Record the resulting counts.
3. In a fresh flow switch languages after issuance. Confirm the step and email survive and no message is resent. Correct the address and verify the old address's code fails for the new address. Submit a failing password with the current code, then complete with an acceptable one. Use the test suite's controlled clock to verify the exact expiry boundary.
4. With another address, stop Mailpit in the owned stack, request a code, restore Mailpit and observe a bounded recovery attempt. At the cooldown boundary request a replacement and check the previous code is rejected after acceptance. Register once and repeat issuance for the same address. Compare anonymous acknowledgements with other states and verify the existing account receives no message. Exercise the rate-limit responses in the automated suite, so manual quota tests do not interrupt other scenarios.
5. Record locale, viewport, revision, commands, timings and results for all applicable criteria. Keep sample messages, codes, credentials and account contact data out of evidence and attachments. Shut down only the disposable project created for this walkthrough and remove its private test env file.

## Staging and release boundary

Keep the existing local staging diagnostic and authorized canonical admission from [spec 004](../004-ci-isolated-staging/quickstart.md). For registration, verify unauthenticated Nginx returns 401 for the page and API, authenticated traffic reaches Django, and external callers cannot reach the backend port. The default staging smoke exercises the disabled-mail response. Real SMTP acceptance here uses the disposable local mail sink. Record P1.01 evidence in the [ledger](../../docs/project-status.md) and retain the open hosted P0 acceptance gate until the operator completes it.
