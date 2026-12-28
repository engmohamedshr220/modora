"""Exercise the staging stack with synthetic credentials in a disposable local project.

This diagnostic does not admit a candidate or create a persistent rehearsal.
"""

import base64
import copy
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from staging import (
    ROOT,
    check_owner,
    local_engine,
    registration_probe,
    require,
    run,
    validate_config,
)


def expect_rejected(config, project, owner, directory, port):
    try:
        validate_config(config, project, owner, directory, port, ROOT)
    except (KeyError, ValueError):
        return
    raise ValueError("Invalid configuration was accepted")


def seed_schedule_fixture(compose, env):
    email = "schedule-owner@example.invalid"
    password = secrets.token_urlsafe(24)
    visitor_email = "staging-booker@example.invalid"
    visitor_password = secrets.token_urlsafe(24)
    seed_code = (ROOT / "tests/staging_schedule_fixture.py").read_text()
    args = (email, password, visitor_email, visitor_password)
    fixture_input = f"{seed_code}\nimport json\nprint(json.dumps(seed(*{args!r})))\n"
    result = subprocess.run(  # noqa: S603
        [
            *compose,
            "exec",
            "-T",
            "web",
            "python",
            "manage.py",
            "shell",
            "-c",
            "exec(__import__('sys').stdin.read())",
        ],
        input=fixture_input.encode(),
        env=env,
        capture_output=True,
        timeout=60,
        check=False,
    )
    require(result.returncode == 0, "Weekly schedule fixture setup failed")
    seed = json.loads(result.stdout.splitlines()[-1])
    return {
        "MODORA_SCHEDULE_TEST_EMAIL": email,
        "MODORA_SCHEDULE_TEST_PASSWORD": password,
        "MODORA_SCHEDULE_TEST_WORKSPACE": seed["workspace_id"],
        "MODORA_SCHEDULE_TEST_CUSTOMER": seed["customer_id"],
        "MODORA_SCHEDULE_TEST_PROVIDER": seed["provider_id"],
        "MODORA_SCHEDULE_TEST_LOCATION": seed["location_id"],
        "MODORA_SCHEDULE_TEST_SERVICE": seed["service_id"],
        "MODORA_AVAILABILITY_TEST_PROVIDER": seed["availability_provider_id"],
        "MODORA_AVAILABILITY_TEST_LOCATION": seed["availability_location_id"],
        "MODORA_ORG_ROOM": seed["room_id"],
        "MODORA_AVAILABILITY_TEST_DATE": seed["availability_date"],
        "MODORA_AVAILABILITY_TEST_SLOT": json.dumps(seed["availability_slot"]),
        "MODORA_PUBLIC_TEST_GUEST_SLUG": seed["guest_profile_slug"],
        "MODORA_PUBLIC_TEST_ACCOUNT_SLUG": seed["account_profile_slug"],
        "MODORA_PUBLIC_TEST_VISITOR_EMAIL": visitor_email,
        "MODORA_PUBLIC_TEST_VISITOR_PASSWORD": visitor_password,
    }


def seed_lead_fixture(compose, env, email, password):
    fixture = (ROOT / "tests/crm_staging_fixture.py").read_text()
    provider_email = "crm-provider@example.invalid"
    provider_password = secrets.token_urlsafe(32)
    fixture_input = f"{fixture}\nimport json\nprint(json.dumps(seed_crm({email!r}, {password!r}, {provider_email!r}, {provider_password!r})))\n"
    result = subprocess.run(  # noqa: S603
        [
            *compose,
            "exec",
            "-T",
            "web",
            "python",
            "manage.py",
            "shell",
            "-c",
            "exec(__import__('sys').stdin.read())",
        ],
        input=fixture_input.encode(),
        env=env,
        capture_output=True,
        timeout=60,
        check=False,
    )
    require(result.returncode == 0, "CRM lead fixture setup failed")
    seed = json.loads(result.stdout.splitlines()[-1])
    return {
        "MODORA_LEAD_TEST_EMAIL": email,
        "MODORA_LEAD_TEST_PASSWORD": password,
        "MODORA_LEAD_TEST_PROVIDER_EMAIL": provider_email,
        "MODORA_LEAD_TEST_PROVIDER_PASSWORD": provider_password,
        "MODORA_LEAD_TEST_WORKSPACE": seed["workspace_id"],
        "MODORA_LEAD_TEST_BRANCH": seed["branch_id"],
        "MODORA_LEAD_TEST_ASSIGNEE": seed["assignee_id"],
        "MODORA_DEAL_TEST_LEAD": seed["deal_lead_id"],
        "MODORA_FOLLOW_UP_TEST_LEAD": seed["follow_up_lead_id"],
        "MODORA_FOLLOW_UP_TEST_PROVIDER": seed["provider_id"],
        "MODORA_LEAD_TEST_OTHER_WORKSPACE": seed["other_workspace_id"],
        "MODORA_LEAD_TEST_OTHER_LEAD": seed["other_lead_id"],
    }


def run_browser(args, *, cwd, env, timeout):
    result = subprocess.run(  # noqa: S603
        args,
        cwd=cwd,
        env=env,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode == 0:
        return
    details = (result.stdout + result.stderr).decode(errors="replace")
    for name, value in env.items():
        if value and any(marker in name.lower() for marker in ("password", "secret", "token")):
            details = details.replace(value, "[redacted]")
    raise ValueError(f"Playwright browser checks failed:\n{details[-5000:]}")


def verify_booking_fixture(compose, env, probe):
    fixture = (ROOT / "tests/staging_schedule_fixture.py").read_text()
    result = subprocess.run(  # noqa: S603
        [
            *compose,
            "exec",
            "-T",
            "web",
            "python",
            "manage.py",
            "shell",
            "-c",
            "exec(__import__('sys').stdin.read())",
        ],
        input=f"{fixture}\n{probe}()\n".encode(),
        env=env,
        capture_output=True,
        timeout=60,
        check=False,
    )
    require(result.returncode == 0, f"Staging booking probe {probe} failed")


def phase_api_proxy_probe(origin, username, password):
    import urllib.error
    import urllib.request

    authorization = base64.b64encode(f"{username}:{password}".encode()).decode()
    for path in (
        "/v1/payment_gateways",
        "/v1/payments/attempts",
        "/v1/billing_records",
        "/v1/menu_items",
        "/v1/orders",
        "/v1/public/profiles/qa-check/menu",
        "/v1/cases",
        "/v1/case_tasks",
    ):
        for authorized in (False, True):
            headers = {"Authorization": f"Basic {authorization}"} if authorized else {}
            request = urllib.request.Request(origin + path, headers=headers)  # noqa: S310
            try:
                response = urllib.request.urlopen(request, timeout=5)  # noqa: S310
            except urllib.error.HTTPError as error:
                response = error
            with response:
                if not authorized:
                    require(response.status == 401, "Reviewer authentication was bypassed")
                else:
                    require(response.status in (400, 401, 403, 404), "Unexpected API status")
                    require(
                        response.headers.get_content_type()
                        in ("application/json", "application/problem+json"),
                        "API request did not reach Django",
                    )
    webhook = "/v1/payment_webhooks/sandbox/aaaaaaaa-aaaa-4aaa-aaaa-aaaaaaaaaaaa"
    request = urllib.request.Request(  # noqa: S310
        origin + webhook,
        data=b"{}",
        headers={"Authorization": f"Basic {authorization}", "Content-Type": "application/json"},
    )
    try:
        response = urllib.request.urlopen(request, timeout=5)  # noqa: S310
    except urllib.error.HTTPError as error:
        response = error
    with response:
        require(response.status in (400, 403, 404), "Unexpected webhook response")
        require(
            response.headers.get_content_type() in ("application/json", "application/problem+json"),
            "Webhook request did not reach Django",
        )
    print("P10–P12 API routes reached Django behind reviewer authentication.", flush=True)


def session_probe(origin, username, password):
    import urllib.error
    import urllib.request

    authorization = base64.b64encode(f"{username}:{password}".encode()).decode()
    for path in ("/sign-in", "/v1/identity/sessions/csrf", "/v1/identity/sessions/current"):
        for authorized in (False, True):
            headers = {"Authorization": f"Basic {authorization}"} if authorized else {}
            request = urllib.request.Request(origin + path, headers=headers)  # noqa: S310
            try:
                with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
                    require(
                        authorized and path != "/v1/identity/sessions/current",
                        "Unexpected session access",
                    )
                    if path.endswith("/csrf"):
                        require(bool(json.load(response).get("csrf_token")), "Missing CSRF proof")
            except urllib.error.HTTPError as error:
                expected = 401
                require(
                    error.code == expected and (not authorized or path.endswith("/current")),
                    "Unexpected session response",
                )
                if authorized:
                    require(
                        json.load(error).get("code") == "authentication_required",
                        "Proxy did not reach identity",
                    )


def recovery_probe(origin, username, password):
    import urllib.error
    import urllib.request

    authorization = base64.b64encode(f"{username}:{password}".encode()).decode()
    for path in ("/recover-account", "/v1/identity/sessions/csrf", "/v1/identity/recovery/request"):
        for authorized in (False, True):
            headers = {"Authorization": f"Basic {authorization}"} if authorized else {}
            data = None
            if path.endswith("/request"):
                data = b'{"email":"synthetic@example.com"}'
                headers.update({"Content-Type": "application/json", "Origin": origin})
            request = urllib.request.Request(origin + path, data=data, headers=headers)  # noqa: S310
            try:
                with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
                    require(
                        authorized and not path.endswith("/request"), "Unexpected recovery access"
                    )
                    if path.endswith("/csrf"):
                        require(bool(json.load(response).get("csrf_token")), "Missing CSRF proof")
            except urllib.error.HTTPError as error:
                require(
                    error.code == (403 if authorized and path.endswith("/request") else 401)
                    and (not authorized or path.endswith("/request")),
                    "Unexpected recovery response",
                )


def workspace_probe(origin, username, password):
    import urllib.error
    import urllib.request

    authorization = base64.b64encode(f"{username}:{password}".encode()).decode()
    for path, method, expected in (
        ("/v1/workspaces/owned", "GET", 401),
        ("/v1/workspaces", "POST", 403),
        ("/v1/workspaces/current", "GET", 401),
        ("/v1/workspaces/current", "PATCH", 403),
    ):
        for authorized in (False, True):
            headers = {"Authorization": f"Basic {authorization}"} if authorized else {}
            data = None
            if path.endswith("/current"):
                headers["Modora-Workspace"] = "00000000-0000-4000-8000-000000000001"
            if method in ("POST", "PATCH"):
                headers.update({"Content-Type": "application/json", "Origin": origin})
                data = b"{}"
            request = urllib.request.Request(  # noqa: S310
                origin + path, data=data, headers=headers, method=method
            )
            try:
                urllib.request.urlopen(request, timeout=5).close()  # noqa: S310
            except urllib.error.HTTPError as error:
                require(
                    error.code == (expected if authorized else 401), "Unexpected workspace response"
                )
                if authorized:
                    require(
                        error.headers.get("Cache-Control") == "no-store",
                        "Missing private cache control",
                    )
                    require(bool(error.headers.get("Modora-Request-Id")), "Missing request ID")
                    code = "authentication_required" if method == "GET" else "permission_denied"
                    require(
                        json.load(error).get("code") == code, "Proxy did not reach workspace API"
                    )
            else:
                raise ValueError("Workspace probe unexpectedly succeeded")


def credential_probe(origin, username, password):
    import urllib.error
    import urllib.request

    authorization = base64.b64encode(f"{username}:{password}".encode()).decode()
    for path in ("/v1/api_credentials", "/v1/api_credentials/self"):
        for authorized in (False, True):
            headers = {"Modora-Workspace": "00000000-0000-4000-8000-000000000001"}
            if authorized:
                headers["Authorization"] = f"Basic {authorization}"
            request = urllib.request.Request(origin + path, headers=headers)  # noqa: S310
            try:
                urllib.request.urlopen(request, timeout=5).close()  # noqa: S310
            except urllib.error.HTTPError as error:
                if path.endswith("/self"):
                    require(error.code == 404, "Credential inspection exposed through staging")
                else:
                    require(error.code == 401, "Unexpected credential management response")
                    if authorized:
                        require(
                            json.load(error).get("code") == "authentication_required",
                            "Proxy did not reach credential management",
                        )
                        require(
                            error.headers.get("Cache-Control") == "no-store",
                            "Missing cache control",
                        )
            else:
                raise ValueError("Credential probe unexpectedly succeeded")


def main():
    docker, _, env = local_engine()
    project = "modora-stage-" + secrets.token_hex(12)
    owner = secrets.token_hex(16)
    port = int(os.environ.get("MODORA_LOCAL_TEST_PORT", "19876"))
    require(1 <= port <= 65535, "Invalid port")
    password = secrets.token_hex(24)
    hashed = (
        subprocess.run(  # noqa: S603
            ["openssl", "passwd", "-apr1", "-stdin"],  # noqa: S607
            input=password.encode(),
            capture_output=True,
            check=True,
        )
        .stdout.decode()
        .strip()
    )
    with tempfile.TemporaryDirectory(prefix="modora-local-stage-") as temporary:
        directory = Path(temporary)
        reviewers = directory / "reviewers"
        reviewers.write_text(f"smoke:{hashed}\n")
        reviewers.chmod(0o444)
        values = {
            "DJANGO_SECRET_KEY": secrets.token_hex(32),
            "POSTGRES_PASSWORD": secrets.token_hex(32),
            "POSTGRES_DB": "modora_stage",
            "POSTGRES_USER": "modora_stage",
            "MODORA_PAYMENTS_SANDBOX_ENABLED": "1",
            "LEGAL_DOCUMENT_ENCRYPTION_KEY": base64.urlsafe_b64encode(
                secrets.token_bytes(32)
            ).decode(),
            "PAYMENT_GATEWAY_SECRET_KEY": base64.urlsafe_b64encode(
                secrets.token_bytes(32)
            ).decode(),
            "MODORA_OWNER": owner,
            "MODORA_STAGING_PORT": str(port),
            "MODORA_REVIEWERS_FILE": str(reviewers),
        }
        envfile = directory / "env"
        envfile.write_text("".join(f"{key}={value}\n" for key, value in values.items()))
        compose = [
            *docker,
            "compose",
            "--project-directory",
            str(ROOT),
            "--env-file",
            str(envfile),
            "-p",
            project,
            "-f",
            str(ROOT / "compose.yaml"),
            "-f",
            str(ROOT / "compose.staging.yaml"),
        ]
        config = json.loads(run([*compose, "config", "--format", "json"], env=env))
        validate_config(config, project, owner, directory, port, ROOT)
        for service, field, value in (
            ("web", "ports", [{"published": "8000"}]),
            ("shell", "volumes", [{"type": "bind", "source": str(directory), "target": "/bad"}]),
            ("web", "network_mode", "host"),
        ):
            bad = copy.deepcopy(config)
            bad["services"][service][field] = value
            expect_rejected(bad, project, owner, directory, port)
        bad = copy.deepcopy(config)
        bad["services"]["web"]["environment"]["POSTGRES_HOST"] = "outside"
        expect_rejected(bad, project, owner, directory, port)
        print("Local staging configuration and rejection checks passed.", flush=True)
        check_owner(docker, env, project, owner)
        allocated = False
        try:
            allocated = True
            run([*compose, "build", "web", "shell"], env=env, timeout=900)
            failure = directory / "failure.yaml"
            failure.write_text(
                'services:\n  migrate:\n    command: ["python", "-c", "raise SystemExit(1)"]\n'
            )
            try:
                run(
                    [
                        *compose,
                        "-f",
                        str(failure),
                        "up",
                        "-d",
                        "--wait",
                        "--wait-timeout",
                        "90",
                        "shell",
                    ],
                    env=env,
                    timeout=120,
                )
            except ValueError:
                pass
            else:
                raise ValueError("Failing migration was accepted")
            running = run([*compose, "ps", "--status", "running", "--services"], env=env).decode()
            require(
                not set(running.split()) & {"web", "worker", "beat", "shell"},
                "Services started after a failed migration",
            )
            print("Failed migration withheld startup.", flush=True)
            check_owner(docker, env, project, owner)
            run([*compose, "down", "--volumes", "--remove-orphans"], env=env)
            run([*compose, "run", "--rm", "migrate"], env=env, timeout=300)
            run(
                [*compose, "up", "-d", "--wait", "--wait-timeout", "180", "shell"],
                env=env,
                timeout=240,
            )
            run(
                [
                    *compose,
                    "exec",
                    "-T",
                    "web",
                    "python",
                    "-c",
                    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=5).close()",
                ],
                env=env,
            )
            run(
                [*compose, "exec", "-T", "web", "python", "-m", "modora.runtime_smoke"],
                env=env,
                timeout=40,
            )
            import urllib.error
            import urllib.request

            origin = f"http://127.0.0.1:{port}"
            registration_probe(origin, "smoke", password)
            phase_api_proxy_probe(origin, "smoke", password)
            session_probe(origin, "smoke", password)
            recovery_probe(origin, "smoke", password)
            workspace_probe(origin, "smoke", password)
            credential_probe(origin, "smoke", password)
            for path in ("/", "/index.html", "/recover-account"):
                try:
                    urllib.request.urlopen(origin + path, timeout=5).close()  # noqa: S310
                except urllib.error.HTTPError as error:
                    require(error.code == 401, "Unexpected response")
                else:
                    raise ValueError("Unauthenticated access was allowed")
            browser_env = dict(
                os.environ,
                MODORA_STAGING_ORIGIN=origin,
                MODORA_REVIEWER_USER="smoke",
                MODORA_REVIEWER_PASSWORD=password,
            )
            run_browser(
                ["npx", "playwright", "test", "shell.spec.ts", "--grep", "1280px"],
                cwd=ROOT / "frontend",
                env=browser_env,
                timeout=120,
            )
            browser_env.update(seed_schedule_fixture(compose, env))
            lead_email = "crm-owner@example.invalid"
            lead_password = secrets.token_urlsafe(24)
            browser_env.update(seed_lead_fixture(compose, env, lead_email, lead_password))
            run_browser(
                [
                    "npx",
                    "playwright",
                    "test",
                    "workspace-org-coordination-live.spec.ts",
                    "workspace-schedule-live.spec.ts",
                    "public-appointment-booking-live.spec.ts",
                    "workspace-leads-live.spec.ts",
                    "workspace-deals-live.spec.ts",
                    "workspace-follow-ups-live.spec.ts",
                    "--workers=1",
                ],
                cwd=ROOT / "frontend",
                env=browser_env,
                timeout=300,
            )
            verify_booking_fixture(compose, env, "verify_public_bookings")
            verify_booking_fixture(compose, env, "verify_scheduled_capacity_expiry")
            print(
                "Celery Beat expired a held booking, restored seats, and recorded one event and audit entry."
            )
            sys.path.insert(0, str(ROOT))
            from tests.staging_p10_p12_probe import run_live_p10_p12_workflows

            run_live_p10_p12_workflows(compose, env, origin, "smoke", password)
            print("Private document bytes survived web container recreation.", flush=True)
            try:
                run([*compose, "exec", "-T", "web", "python", "-c", "raise SystemExit(1)"], env=env)
            except ValueError:
                print("Simulated failed smoke withheld readiness.", flush=True)
            else:
                raise ValueError("Failing smoke was accepted")
            print(
                "Local staging migration, health, worker, authentication and browser checks passed.",
                flush=True,
            )
        finally:
            if allocated:
                check_owner(docker, env, project, owner)
                run([*compose, "down", "--volumes", "--remove-orphans"], env=env, timeout=180)
                print("Disposable staging resources removed.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"Local staging check failed: {error}", file=sys.stderr)
        sys.exit(1)
