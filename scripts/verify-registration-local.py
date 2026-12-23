"""Run the live registration walkthrough in an owned disposable local project."""

import argparse
import base64
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from staging import ROOT, check_owner, local_engine, require, run


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sessions", action="store_true")
    parser.add_argument("--recovery", action="store_true")
    parser.add_argument("--workspace", action="store_true")
    args = parser.parse_args()
    docker, _, env = local_engine()
    node = shutil.which("node")
    require(node, "Node is required")
    owner = secrets.token_hex(16)
    project = "modora-reg-" + owner
    ports = set()
    while len(ports) < 3:
        ports.add(free_port())
    web, mail, vite = sorted(ports)
    origin = f"http://127.0.0.1:{vite}"
    with tempfile.TemporaryDirectory(prefix="modora-registration-") as temporary:
        directory = Path(temporary)
        envfile = directory / "env"
        values = {
            "DJANGO_SECRET_KEY": secrets.token_hex(32),
            "POSTGRES_PASSWORD": secrets.token_hex(32),
            "POSTGRES_DB": "modora",
            "POSTGRES_USER": "modora",
            "REGISTRATION_CODE_KEY": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
            "REGISTRATION_ORIGIN": origin,
            "PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP": "1",
            "MODORA_WEB_PORT": str(web),
            "MODORA_MAILPIT_PORT": str(mail),
        }
        envfile.write_text("".join(f"{key}={value}\n" for key, value in values.items()))
        envfile.chmod(0o600)
        overlay = directory / "owner.yaml"
        overlay.write_text(
            "services:\n"
            + "".join(
                f"  {name}:\n    labels:\n      modora.owner: {owner}\n"
                for name in ("postgres", "redis", "migrate", "web", "worker", "mailpit")
            )
            + f"networks:\n  default:\n    labels:\n      modora.owner: {owner}\n"
            + f"volumes:\n  postgres_data:\n    labels:\n      modora.owner: {owner}\n"
        )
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
            str(ROOT / "compose.registration.yaml"),
            "-f",
            str(overlay),
        ]
        config = json.loads(run([*compose, "config", "--format", "json"], env=env))
        for name, service in config["services"].items():
            require(service["labels"]["modora.owner"] == owner, "Missing ownership")
            require(
                not service.get("network_mode") and not service.get("privileged"), "Unsafe service"
            )
            published = service.get("ports", [])
            if name in ("web", "mailpit"):
                require(
                    len(published) == 1 and published[0]["host_ip"] == "127.0.0.1",
                    "Unsafe listener",
                )
            else:
                require(not published, "Unexpected listener")
        check_owner(docker, env, project, owner)
        vite_process = None
        allocated = False
        try:
            allocated = True
            run(
                [*compose, "up", "-d", "--build", "--wait", "--wait-timeout", "180"],
                env=env,
                timeout=900,
            )
            browser_env = dict(
                os.environ,
                MODORA_LIVE_ORIGIN=origin,
                MODORA_LIVE_MAIL=f"http://127.0.0.1:{mail}",
                MODORA_LIVE_COMPOSE=json.dumps(compose),
                MODORA_WEB_PORT=str(web),
            )
            browser_env.pop("MODORA_LIVE_RECOVERY", None)
            if args.recovery:
                browser_env["MODORA_LIVE_RECOVERY"] = "1"
            browser_env.pop("MODORA_LIVE_SESSIONS", None)
            if args.sessions:
                browser_env["MODORA_LIVE_SESSIONS"] = "1"
            browser_env.pop("MODORA_LIVE_WORKSPACE", None)
            if args.workspace:
                browser_env["MODORA_LIVE_WORKSPACE"] = "1"
            vite_process = subprocess.Popen(  # noqa: S603
                [node, "node_modules/vite/bin/vite.js", "--port", str(vite)],
                cwd=ROOT / "frontend",
                env=browser_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            import urllib.error
            import urllib.request

            for _ in range(60):
                require(vite_process.poll() is None, "Vite stopped")
                try:
                    urllib.request.urlopen(origin, timeout=1).close()  # noqa: S310
                    break
                except (OSError, urllib.error.URLError):
                    time.sleep(1)
            else:
                raise ValueError("Vite did not start")
            result = subprocess.run(  # noqa: S603
                [node, "scripts/registration-live.mjs"],
                cwd=ROOT / "frontend",
                env=browser_env,
                capture_output=True,
                text=True,
                timeout=480 if args.recovery or args.workspace else 240,
                check=False,
            )
            if result.returncode != 0:
                reason = (
                    "browser launch"
                    if "browserType.launch" in result.stderr
                    else "process or walkthrough"
                )
                markers = re.findall(
                    r"ERR_[A-Z_]+|(?:registration-live|workspace-live)\.mjs:\d+|(?:TypeError|SyntaxError|ReferenceError|Error):",
                    result.stderr,
                )
                raise ValueError(
                    f"Live walkthrough failed ({reason}, exit {result.returncode}, {markers[:8]}): {result.stdout.strip()}"
                )
            print(result.stdout.strip(), flush=True)
            counts = run(
                [
                    *compose,
                    "exec",
                    "-T",
                    "web",
                    "python",
                    "-c",
                    "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','modora.settings'); "
                    "import django; django.setup(); "
                    "from apps.identity.models import PlatformAccount, PlatformSession; "
                    "from django.contrib.sessions.models import Session; "
                    "from django.contrib.auth import get_user_model; "
                    "assert PlatformAccount.objects.count() == 6; "
                    "assert get_user_model().objects.count() == 6; assert Session.objects.count() == 0; "
                    "assert PlatformSession.objects.count() == 0; "
                    "from apps.workspaces.models import Workspace, Membership, ProvisioningReceipt; "
                    "from apps.integrations.models import Event; "
                    + (
                        "assert Workspace.objects.count() == 2; "
                        "assert Membership.objects.filter(role='owner',status='active',user_id=__import__('django').db.models.F('workspace__owner_id')).count() == 2; "
                        "assert Event.objects.filter(type='workspace.created',actor_id=__import__('django').db.models.F('workspace__membership__id')).count() == 2; "
                        "assert ProvisioningReceipt.objects.filter(account_id=__import__('django').db.models.F('workspace__owner_id')).count() == 2; "
                        "assert Event.objects.filter(type='workspace.updated',actor_id=__import__('django').db.models.F('workspace__membership__id')).count() == 4; "
                        "assert sorted(Event.objects.filter(type='workspace.updated').values('workspace_id').annotate(n=__import__('django').db.models.Count('id')).values_list('n',flat=True)) == [1,3]; "
                        "assert Workspace.objects.filter(currency='USD',time_zone='Asia/Dubai').count() == 1; "
                        "assert Workspace.objects.filter(currency='AED').count() == 1; "
                        "assert Event.objects.count() == 6; assert ProvisioningReceipt.objects.count() == 2"
                        if args.workspace
                        else "assert Workspace.objects.count() == 0"
                    ),
                ],
                env=env,
            )
            require(not counts.strip(), "Unexpected count output")
            print("Verified accounts: 6; credentials: 6; sessions: 0.", flush=True)
            if args.workspace:
                print(
                    "Verified workspaces: 2; creation events: 2; update events: 4; receipts: 2.",
                    flush=True,
                )
        finally:
            if vite_process:
                vite_process.terminate()
                vite_process.wait(timeout=15)
            if allocated:
                check_owner(docker, env, project, owner)
                run([*compose, "down", "--volumes", "--remove-orphans"], env=env, timeout=180)
                print("Owned registration project removed.", flush=True)


if __name__ == "__main__":
    main()
