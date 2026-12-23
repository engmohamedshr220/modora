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
                not set(running.split()) & {"web", "worker", "shell"},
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
            session_probe(origin, "smoke", password)
            recovery_probe(origin, "smoke", password)
            workspace_probe(origin, "smoke", password)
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
            run(
                ["npx", "playwright", "test", "shell.spec.ts", "--grep", "1280px"],
                cwd=ROOT / "frontend",
                env=browser_env,
                timeout=120,
            )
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
