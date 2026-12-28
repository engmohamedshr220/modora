"""Private staging rehearsal. Operator configuration lives outside the checkout."""

import argparse
import base64
import getpass
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path.home() / ".config/modora/staging.json"
STATE = Path.home() / ".local/state/modora/staging"
WORKFLOW = ".github/workflows/ci.yml"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def registration_probe(origin, username, password):
    import urllib.error
    import urllib.request

    url = origin + "/v1/identity/registrations/request"
    body = b'{"email":"synthetic@example.com"}'
    headers = {"Content-Type": "application/json", "Origin": origin}
    for authorized, expected in ((False, 401), (True, 503)):
        current = dict(headers)
        if authorized:
            token = base64.b64encode(f"{username}:{password}".encode()).decode()
            current["Authorization"] = f"Basic {token}"
        request = urllib.request.Request(url, data=body, headers=current)  # noqa: S310
        try:
            urllib.request.urlopen(request, timeout=5).close()  # noqa: S310
        except urllib.error.HTTPError as error:
            require(error.code == expected, "Unexpected registration response")
        else:
            raise ValueError("Registration probe unexpectedly succeeded")


def private_file(path):
    path = path.resolve(strict=True)
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid(), "Invalid private file")
    require(info.st_mode & 0o077 == 0, "Private file permissions are required")
    require(not path.is_relative_to(ROOT), "Private files must be outside the checkout")
    return path


def run(args, *, env=None, cwd=None, timeout=120):
    result = subprocess.run(  # noqa: S603
        args, cwd=cwd, env=env, capture_output=True, timeout=timeout, check=False
    )
    require(result.returncode == 0, f"{Path(args[0]).name} command failed")
    return result.stdout


def json_run(args, **kwargs):
    return json.loads(run(args, **kwargs))


def clean_env():
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(Path.home()),
        "DOCKER_CONFIG": os.environ.get("DOCKER_CONFIG", str(Path.home() / ".docker")),
    }


def local_engine():
    require(
        not os.environ.get("DOCKER_HOST") and not os.environ.get("DOCKER_CONTEXT"),
        "Unset Docker target overrides",
    )
    env = clean_env()
    context = run(["docker", "context", "show"], env=env).decode().strip()
    endpoint = (
        run(
            ["docker", "context", "inspect", context, "--format", "{{.Endpoints.docker.Host}}"],
            env=env,
        )
        .decode()
        .strip()
    )
    require(endpoint.startswith(("unix://", "npipe://")), "Local Docker socket required")
    docker = ["docker", "--context", context]
    info = json_run([*docker, "info", "--format", "{{json .}}"], env=env)
    version = run([*docker, "version", "--format", "{{.Server.Version}}"], env=env).decode()
    require(int(version.split(".")[0]) >= 28, "Docker Engine 28 or newer required")
    compose_version = run([*docker, "compose", "version", "--short"], env=env).decode().strip()
    numbers = re.match(r"v?(\d+)\.(\d+)\.(\d+)", compose_version)
    require(
        numbers and tuple(map(int, numbers.groups())) >= (2, 24, 4),
        "Compose 2.24.4 or newer required",
    )
    require(info.get("ID"), "Docker engine identity unavailable")
    return docker, info["ID"], env


def admit(config, revision, run_id):
    repository = config["repository"]
    require(
        re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9_][A-Za-z0-9_.-]*", repository
        ),
        "Invalid canonical repository",
    )
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Full lowercase commit SHA required")
    require(re.fullmatch(r"[1-9][0-9]*", run_id), "Positive CI run ID required")
    workflow = json_run(
        ["gh", "api", "--hostname", "github.com", f"repos/{repository}/actions/workflows/ci.yml"]
    )
    record = json_run(
        ["gh", "api", "--hostname", "github.com", f"repos/{repository}/actions/runs/{run_id}"]
    )
    validate_run(repository, revision, run_id, workflow, record)
    return repository, record["run_attempt"]


def validate_run(repository, revision, run_id, workflow, record):
    require(
        workflow["path"] == WORKFLOW and record["workflow_id"] == workflow["id"],
        "Unexpected workflow",
    )
    require(
        str(record["id"]) == run_id and record["repository"]["full_name"] == repository,
        "Unexpected repository or run",
    )
    require(
        record["event"] == "push"
        and record["head_branch"] == "main"
        and record["head_sha"] == revision,
        "Unexpected event, branch or revision",
    )
    require(
        record["status"] == "completed"
        and record["conclusion"] == "success"
        and isinstance(record["run_attempt"], int)
        and record["run_attempt"] > 0,
        "CI attempt has not passed",
    )


def export_source(repository, revision, directory):
    bare = directory / "repository.git"
    run(["git", "init", "--bare", str(bare)])
    run(
        [
            "git",
            "-C",
            str(bare),
            "-c",
            "credential.helper=",
            "-c",
            "credential.helper=!gh auth git-credential",
            "fetch",
            "--no-tags",
            f"https://github.com/{repository}.git",
            "refs/heads/main",
        ],
        timeout=300,
    )
    run(["git", "-C", str(bare), "merge-base", "--is-ancestor", revision, "FETCH_HEAD"])
    archive = directory / "source.tar"
    with archive.open("wb") as output:
        result = subprocess.run(  # noqa: S603
            ["git", "-C", str(bare), "archive", revision],  # noqa: S607
            stdout=output,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=False,
        )
    require(result.returncode == 0, "Source export failed")
    source = directory / "source"
    source.mkdir()
    with tarfile.open(archive) as bundle:
        bundle.extractall(source, filter="data")
    archive.unlink()
    shutil.rmtree(bare)
    return source


def compose_args(docker, directory, project):
    source = directory / "source"
    return [
        *docker,
        "compose",
        "--project-directory",
        str(source),
        "--env-file",
        str(directory / "env"),
        "-p",
        project,
        "-f",
        str(source / "compose.yaml"),
        "-f",
        str(source / "compose.staging.yaml"),
    ]


def check_owner(docker, env, project, owner):
    for kind, listing in (
        ("container", ["ps", "-aq"]),
        ("network", ["network", "ls", "-q"]),
        ("volume", ["volume", "ls", "-q"]),
    ):
        ids = (
            run(
                [*docker, *listing, "--filter", f"label=com.docker.compose.project={project}"],
                env=env,
            )
            .decode()
            .split()
        )
        for resource in ids:
            info = json_run([*docker, kind, "inspect", resource], env=env)[0]
            labels = info["Config"]["Labels"] if kind == "container" else info["Labels"]
            require(labels.get("modora.owner") == owner, "Resource ownership mismatch")


def validate_config(config, project, owner, directory, port, source=None):
    source = source or directory / "source"
    services = config["services"]
    require(
        set(services) == {"postgres", "redis", "migrate", "web", "worker", "beat", "shell"},
        "Unexpected staging services",
    )
    for name, service in services.items():
        require(service.get("labels", {}).get("modora.owner") == owner, "Missing service owner")
        require(
            service.get("networks") == {"default": None}
            and not service.get("network_mode")
            and not service.get("privileged")
            and not service.get("devices")
            and not service.get("extra_hosts")
            and not any(
                service.get(key)
                for key in (
                    "external_links",
                    "volumes_from",
                    "pid",
                    "ipc",
                    "cap_add",
                    "secrets",
                    "configs",
                )
            ),
            "Unexpected service network or privileges",
        )
        if name in {"web", "worker", "beat", "migrate", "shell"}:
            require(
                service.get("image") == f"{project}-{'shell' if name == 'shell' else 'app'}:local",
                "Unexpected application image",
            )
            build = service.get("build", {})
            require(build.get("context") == str(source), "Unexpected build context")
        if name == "shell":
            ports = service.get("ports", [])
            require(
                len(ports) == 1
                and ports[0].get("host_ip") == "127.0.0.1"
                and str(ports[0].get("published")) == str(port)
                and ports[0].get("target") == 8080,
                "Unexpected shell listener",
            )
            mounts = service.get("volumes", [])
            require(
                len(mounts) == 1
                and mounts[0]["type"] == "bind"
                and mounts[0]["source"] == str(directory / "reviewers")
                and mounts[0]["target"] == "/run/secrets/reviewers"
                and mounts[0].get("read_only"),
                "Unexpected reviewer mount",
            )
        else:
            require(not service.get("ports"), "Unexpected published port")
            if name == "postgres":
                require(
                    service.get("volumes")
                    == [
                        {
                            "type": "volume",
                            "source": "postgres_data",
                            "target": "/var/lib/postgresql/data",
                            "volume": {},
                        }
                    ],
                    "Unexpected database mount",
                )
            elif name == "web":
                require(
                    service.get("volumes")
                    == [
                        {
                            "type": "volume",
                            "source": "legal_documents",
                            "target": "/var/lib/modora/legal-documents",
                            "volume": {},
                        }
                    ],
                    "Unexpected document storage mount",
                )
            else:
                require(not service.get("volumes"), "Unexpected service mount")
        if name in {"web", "worker", "beat", "migrate"}:
            settings = service["environment"]
            require(
                settings["POSTGRES_HOST"] == "postgres"
                and settings["POSTGRES_DB"] == "modora_stage"
                and settings["POSTGRES_USER"] == "modora_stage"
                and settings["REDIS_CACHE_URL"] == "redis://redis:6379/1"
                and settings["CELERY_BROKER_URL"] == "redis://redis:6379/0"
                and settings["CELERY_RESULT_BACKEND"] == "redis://redis:6379/2",
                "Unexpected application targets",
            )
    require(set(config["networks"]) == {"default"}, "Unexpected staging networks")
    require(
        set(config["volumes"]) == {"postgres_data", "legal_documents"}, "Unexpected staging volumes"
    )
    for kind, expected in (
        ("networks", "default"),
        ("volumes", "postgres_data"),
        ("volumes", "legal_documents"),
    ):
        resource = config[kind][expected]
        require(
            resource["name"] == f"{project}_{expected}"
            and not resource.get("external")
            and resource.get("labels", {}).get("modora.owner") == owner,
            "Unexpected staging resource ownership",
        )


def evidence(directory, record):
    path = directory / "evidence.json"
    temporary = directory / "evidence.tmp"
    temporary.write_text(json.dumps(record, indent=2) + "\n")
    temporary.replace(path)


def timestamp():
    return datetime.now(UTC).isoformat()


def clean_project(directory, identity, docker, engine_id, env):
    require(
        identity["engine_id"] == engine_id and identity["context"] == docker[-1],
        "Docker engine changed",
    )
    project = identity["project"]
    check_owner(docker, env, project, identity["owner"])
    if (directory / "env").exists():
        run(
            [
                *compose_args(docker, directory, project),
                "down",
                "--volumes",
                "--remove-orphans",
                "--timeout",
                "15",
            ],
            env=env,
            timeout=180,
        )
    for name in ("env", "reviewers"):
        (directory / name).unlink(missing_ok=True)
    for name in ("source", "repository.git"):
        if (directory / name).exists():
            shutil.rmtree(directory / name)


def rehearse(args):
    require(1 <= args.port <= 65535, "Invalid staging port")
    config = json.loads(private_file(CONFIG).read_text())
    reviewers = private_file(Path(args.reviewers_file))
    require(reviewers != CONFIG and reviewers.stat().st_size > 0, "Invalid reviewer file")
    docker, engine_id, env = local_engine()
    repository, attempt = admit(config, args.revision, args.ci_run)
    username = os.environ.get("MODORA_REVIEWER_USER") or input("Reviewer username: ")
    password = os.environ.get("MODORA_REVIEWER_PASSWORD") or getpass.getpass("Reviewer password: ")
    require(username and password, "Reviewer credentials required")
    project = "modora-stage-" + secrets.token_hex(12)
    owner = secrets.token_hex(16)
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(
        STATE.stat().st_uid == os.getuid() and STATE.stat().st_mode & 0o077 == 0,
        "Private staging state directory required",
    )
    directory = STATE / project
    directory.mkdir(mode=0o700)
    identity = {"project": project, "owner": owner, "context": docker[-1], "engine_id": engine_id}
    (directory / "identity.json").write_text(json.dumps(identity))
    record = {
        "project": project,
        "revision": args.revision,
        "repository": repository,
        "run_id": args.ci_run,
        "run_attempt": attempt,
        "started_at": timestamp(),
        "checks": {"admission": "passed"},
        "result": "failed",
    }
    step = "source-export"
    allocated = False
    try:
        source = export_source(repository, args.revision, directory)
        step = "configuration"
        shutil.copyfile(reviewers, directory / "reviewers")
        # The private parent protects the copy. The container's unprivileged UID reads the bind.
        (directory / "reviewers").chmod(0o444)
        values = {
            "DJANGO_SECRET_KEY": secrets.token_hex(32),
            "POSTGRES_PASSWORD": secrets.token_hex(32),
            "POSTGRES_DB": "modora_stage",
            "POSTGRES_USER": "modora_stage",
            "MODORA_OWNER": owner,
            "MODORA_STAGING_PORT": str(args.port),
            "MODORA_REVIEWERS_FILE": str(directory / "reviewers"),
        }
        (directory / "env").write_text("".join(f"{k}={v}\n" for k, v in values.items()))
        (directory / "env").chmod(0o600)
        compose = compose_args(docker, directory, project)
        effective = json_run([*compose, "config", "--format", "json"], env=env)
        validate_config(effective, project, owner, directory, args.port)
        check_owner(docker, env, project, owner)
        record["checks"][step] = "passed"
        allocated = True
        step = "build"
        run([*compose, "build", "web", "shell"], env=env, timeout=900)
        record["checks"][step] = "passed"
        step = "migration"
        run([*compose, "run", "--rm", "migrate"], env=env, timeout=300)
        record["checks"][step] = "passed"
        step = "startup"
        run(
            [*compose, "up", "-d", "--wait", "--wait-timeout", "180", "shell"], env=env, timeout=240
        )
        record["checks"][step] = "passed"
        step = "health"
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
        record["checks"][step] = "passed"
        step = "worker"
        run(
            [*compose, "exec", "-T", "web", "python", "-m", "modora.runtime_smoke"],
            env=env,
            timeout=40,
        )
        record["checks"][step] = "passed"
        step = "unauthenticated"
        import urllib.error
        import urllib.request

        origin = f"http://127.0.0.1:{args.port}"
        registration_probe(origin, username, password)
        for path in ("/", "/index.html"):
            try:
                urllib.request.urlopen(origin + path, timeout=5).close()  # noqa: S310
                raise ValueError("Unauthenticated access was allowed")
            except urllib.error.HTTPError as error:
                require(error.code == 401, "Unexpected unauthenticated response")
        record["checks"][step] = "passed"
        step = "browser"
        frontend = source / "frontend"
        require(
            run(["node", "--version"]).decode().strip().lstrip("v")
            == (frontend / ".nvmrc").read_text().strip(),
            "Select the pinned Node version",
        )
        run(["npm", "ci"], cwd=frontend, timeout=600)
        run(["npx", "playwright", "install", "chromium"], cwd=frontend, timeout=600)
        browser_env = dict(
            os.environ,
            MODORA_STAGING_ORIGIN=origin,
            MODORA_REVIEWER_USER=username,
            MODORA_REVIEWER_PASSWORD=password,
        )
        run(
            ["npx", "playwright", "test", "shell.spec.ts", "--grep", "1280px"],
            cwd=frontend,
            env=browser_env,
            timeout=120,
        )
        record["checks"][step] = "passed"
        record["result"] = "ready"
        print(f"Staging ready: {project} at {origin} revision {args.revision}")
    except (Exception, KeyboardInterrupt) as error:
        record["failed_step"] = step
        record["checks"][step] = "failed"
        if allocated:
            try:
                clean_project(directory, identity, docker, engine_id, env)
                record["cleanup_result"] = "passed"
            except Exception:
                record["cleanup_result"] = "failed"
        else:
            for name in ("env", "reviewers"):
                (directory / name).unlink(missing_ok=True)
        raise ValueError(f"Rehearsal failed at {step}; evidence at {directory}") from error
    finally:
        record["finished_at"] = timestamp()
        evidence(directory, record)


def down(project):
    require(re.fullmatch(r"modora-stage-[a-f0-9]{24}", project), "Invalid project ID")
    directory = STATE / project
    identity = json.loads(private_file(directory / "identity.json").read_text())
    require(identity["project"] == project, "Invalid project ownership")
    docker, engine_id, env = local_engine()
    clean_project(directory, identity, docker, engine_id, env)
    print(f"Stopped {project}. Evidence retained at {directory}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    rehearsal = sub.add_parser("rehearse")
    rehearsal.add_argument("--revision", required=True)
    rehearsal.add_argument("--ci-run", required=True)
    rehearsal.add_argument("--reviewers-file", required=True)
    rehearsal.add_argument("--port", required=True, type=int)
    stop = sub.add_parser("down")
    stop.add_argument("--project", required=True)
    args = parser.parse_args()
    os.umask(0o077)

    def interrupted(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupted)
    try:
        if args.command == "rehearse":
            rehearse(args)
        else:
            down(args.project)
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired, KeyboardInterrupt) as error:
        print(f"Staging failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
