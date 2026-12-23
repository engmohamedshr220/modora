"""Run destructive fault injection only in temporary copies and owned Compose projects."""

import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from staging import ROOT, local_engine, require, run


def copy_candidate(destination):
    destination.mkdir()
    for name in (
        "Dockerfile",
        ".dockerignore",
        "compose.yaml",
        "compose.ci.yaml",
        "pyproject.toml",
        "uv.lock",
        "manage.py",
    ):
        shutil.copy2(ROOT / name, destination / name)
    for name in ("modora", "apps", "tests", "scripts"):
        shutil.copytree(
            ROOT / name, destination / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )


def replace(path, old, new):
    text = path.read_text()
    require(text.count(old) == 1, "Fault injection target changed")
    path.write_text(text.replace(old, new))


def no_resources(docker, env, project):
    for listing in (["ps", "-aq"], ["network", "ls", "-q"], ["volume", "ls", "-q"]):
        require(
            not run(
                [*docker, *listing, "--filter", f"label=com.docker.compose.project={project}"],
                env=env,
            ).strip(),
            "Owned resources remain",
        )


def main():
    docker, _, docker_env = local_engine()
    with tempfile.TemporaryDirectory(prefix="modora-backend-exercise-") as temporary:
        base = Path(temporary)
        env = dict(os.environ)
        env.pop("GITHUB_ENV", None)
        for case, step in (
            ("drift", "model-drift"),
            ("migration", "database-tests"),
            ("unavailable", "database-readiness"),
        ):
            candidate = base / case
            copy_candidate(candidate)
            if case == "drift":
                replace(
                    candidate / "tests/migration_fixture/models.py",
                    "    label = models.CharField",
                    "    extra = models.BooleanField(default=False)\n    label = models.CharField",
                )
            elif case == "migration":
                replace(
                    candidate / "tests/migration_fixture/migrations/0002_marker_label.py",
                    "    operations = [",
                    '    operations = [\n        migrations.RunSQL("SELECT 1/0"),',
                )
            else:
                replace(
                    candidate / "scripts/verify-backend.sh",
                    "run_step database-readiness",
                    "compose stop postgres\nrun_step database-readiness",
                )
            result = subprocess.run(
                ["bash", "scripts/verify-backend.sh"],  # noqa: S607
                cwd=candidate,
                env=env,
                capture_output=True,
                timeout=300,
                check=False,
            )  # noqa: S603, S607
            output = (result.stdout + result.stderr).decode(errors="replace")
            require(
                result.returncode != 0 and f"failed at {step} " in output,
                f"Unexpected result for {case}; inspect a disposable run",
            )
            projects = set(re.findall(r"modora-ci-[a-f0-9]{32}", output))
            require(len(projects) == 1, "Could not identify the owned project")
            no_resources(docker, docker_env, projects.pop())
            print(f"{case}: failed at {step}, resources removed.", flush=True)

        candidate = base / "overlap"
        copy_candidate(candidate)
        barrier = base / "barrier"
        barrier.mkdir()
        hook = """if [[ "${P004_MARKER:-}" == A || "${P004_MARKER:-}" == B ]]; then
  compose exec -T postgres psql -U modora_ci -d modora_ci -c "CREATE TABLE isolation_marker (value text); INSERT INTO isolation_marker VALUES ('${P004_MARKER}');" >/dev/null
  printf '%s' "$project" > "$P004_BARRIER/$P004_MARKER"
  while [[ ! -e "$P004_BARRIER/release" ]]; do sleep 1; done
fi
"""
        replace(
            candidate / "scripts/verify-backend.sh",
            "run_step ruff-check",
            hook + "run_step ruff-check",
        )
        processes = []
        try:
            for marker in ("A", "B"):
                output = (base / f"{marker}.log").open("wb")
                try:
                    process = subprocess.Popen(
                        ["bash", "scripts/verify-backend.sh"],  # noqa: S607
                        cwd=candidate,
                        env=dict(env, P004_MARKER=marker, P004_BARRIER=str(barrier)),
                        stdout=output,
                        stderr=subprocess.STDOUT,
                    )  # noqa: S603, S607
                finally:
                    output.close()
                processes.append(process)
            deadline = time.monotonic() + 240
            while not all((barrier / marker).exists() for marker in ("A", "B")):
                require(
                    all(p.poll() is None for p in processes) and time.monotonic() < deadline,
                    "Concurrent projects did not reach the barrier",
                )
                time.sleep(1)
            projects = [(barrier / marker).read_text() for marker in ("A", "B")]
            require(projects[0] != projects[1], "Projects collided")

            def read_marker(project):
                container = (
                    run(
                        [
                            *docker,
                            "ps",
                            "-q",
                            "--filter",
                            f"label=com.docker.compose.project={project}",
                            "--filter",
                            "label=com.docker.compose.service=postgres",
                        ],
                        env=docker_env,
                    )
                    .decode()
                    .strip()
                )
                return (
                    run(
                        [
                            *docker,
                            "exec",
                            container,
                            "psql",
                            "-U",
                            "modora_ci",
                            "-d",
                            "modora_ci",
                            "-tAc",
                            "SELECT value FROM isolation_marker",
                        ],
                        env=docker_env,
                    )
                    .decode()
                    .strip()
                )

            require(
                read_marker(projects[0]) == "A" and read_marker(projects[1]) == "B",
                "Isolation marker mismatch",
            )
            processes[0].terminate()
            require(processes[0].wait(timeout=45) != 0, "Interrupted run returned success")
            no_resources(docker, docker_env, projects[0])
            require(read_marker(projects[1]) == "B", "Peer was affected by cleanup")
            (barrier / "release").touch()
            require(processes[1].wait(timeout=300) == 0, "Surviving run failed")
            no_resources(docker, docker_env, projects[1])
            print(
                "Overlap: distinct markers, interrupted cleanup and surviving peer verified.",
                flush=True,
            )
        finally:
            (barrier / "release").touch()
            for process in processes:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=60)


if __name__ == "__main__":
    main()
