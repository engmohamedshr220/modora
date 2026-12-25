import json
import subprocess
import sys
from pathlib import Path

from scripts.ops.check_alerts import evaluate_alerts

REPO_ROOT = Path(__file__).resolve().parents[1]
OPS_DIR = REPO_ROOT / "scripts" / "ops"


def test_check_alerts_healthy():
    findings = evaluate_alerts(
        {
            "healthz_ok": True,
            "error_rate_5xx": 0.001,
            "worker_backlog": 25,
            "backup_age_hours": 12.0,
        }
    )
    assert findings == []


def test_check_alerts_triggers_all_thresholds():
    findings = evaluate_alerts(
        {
            "healthz_ok": False,
            "error_rate_5xx": 0.05,
            "worker_backlog": 2500,
            "backup_age_hours": 30.0,
        }
    )
    checks = {item["check"] for item in findings}
    assert checks == {"healthz", "error_rate_5xx", "worker_backlog", "backup_age_hours"}
    assert all(item["severity"] == "critical" for item in findings)


def test_check_alerts_warnings():
    findings = evaluate_alerts(
        {
            "healthz_ok": True,
            "error_rate_5xx": 0.0,
            "worker_backlog": 600,
            "backup_age_hours": 25.0,
        }
    )
    assert {item["check"]: item["severity"] for item in findings} == {
        "worker_backlog": "warning",
        "backup_age_hours": "warning",
    }


def test_check_alerts_cli_exit_codes():
    ok_proc = subprocess.run(  # noqa: S603
        [sys.executable, str(OPS_DIR / "check_alerts.py")],
        input=json.dumps({"healthz_ok": True, "error_rate_5xx": 0.0}),
        text=True,
        capture_output=True,
        check=False,
    )
    assert ok_proc.returncode == 0
    assert json.loads(ok_proc.stdout)["ok"] is True

    bad_proc = subprocess.run(  # noqa: S603
        [sys.executable, str(OPS_DIR / "check_alerts.py")],
        input=json.dumps({"healthz_ok": False}),
        text=True,
        capture_output=True,
        check=False,
    )
    assert bad_proc.returncode == 1
    assert json.loads(bad_proc.stdout)["ok"] is False


def test_ops_shell_scripts_syntax_valid():
    for name in ("backup_postgres.sh", "restore_postgres.sh", "rollback_release.sh"):
        script = OPS_DIR / name
        assert script.is_file(), f"missing {script}"
        proc = subprocess.run(  # noqa: S603
            ["/bin/bash", "-n", str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"syntax error in {name}: {proc.stderr}"


def test_rollback_refuses_destructive_without_flag():
    script = OPS_DIR / "rollback_release.sh"
    proc = subprocess.run(  # noqa: S603
        ["/bin/bash", str(script), "HEAD", "--destructive-migrations"],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(REPO_ROOT),
    )
    assert proc.returncode != 0
    assert "allow-destructive-migrations" in proc.stderr
