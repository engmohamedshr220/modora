#!/usr/bin/env python3
"""Evaluate operational alert thresholds from health/metrics JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

DEFAULT_THRESHOLDS = {
    "error_rate_5xx_critical": 0.01,
    "worker_backlog_warning": 500,
    "worker_backlog_critical": 2000,
    "backup_age_hours_warning": 24.0,
    "backup_age_hours_critical": 26.0,
}


def evaluate_alerts(
    payload: dict[str, Any],
    thresholds: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    limits = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    findings: list[dict[str, Any]] = []

    if payload.get("healthz_ok") is False:
        findings.append(
            {
                "check": "healthz",
                "severity": "critical",
                "message": "Health endpoint reported unhealthy status.",
                "value": False,
            }
        )

    error_rate = payload.get("error_rate_5xx")
    if isinstance(error_rate, (int, float)) and error_rate > limits["error_rate_5xx_critical"]:
        findings.append(
            {
                "check": "error_rate_5xx",
                "severity": "critical",
                "message": "5xx error rate exceeded critical threshold.",
                "value": error_rate,
                "threshold": limits["error_rate_5xx_critical"],
            }
        )

    backlog = payload.get("worker_backlog")
    if isinstance(backlog, (int, float)):
        if backlog > limits["worker_backlog_critical"]:
            findings.append(
                {
                    "check": "worker_backlog",
                    "severity": "critical",
                    "message": "Worker backlog exceeded critical threshold.",
                    "value": backlog,
                    "threshold": limits["worker_backlog_critical"],
                }
            )
        elif backlog > limits["worker_backlog_warning"]:
            findings.append(
                {
                    "check": "worker_backlog",
                    "severity": "warning",
                    "message": "Worker backlog exceeded warning threshold.",
                    "value": backlog,
                    "threshold": limits["worker_backlog_warning"],
                }
            )

    backup_age = payload.get("backup_age_hours")
    if isinstance(backup_age, (int, float)):
        if backup_age > limits["backup_age_hours_critical"]:
            findings.append(
                {
                    "check": "backup_age_hours",
                    "severity": "critical",
                    "message": "Backup age exceeded critical threshold.",
                    "value": backup_age,
                    "threshold": limits["backup_age_hours_critical"],
                }
            )
        elif backup_age > limits["backup_age_hours_warning"]:
            findings.append(
                {
                    "check": "backup_age_hours",
                    "severity": "warning",
                    "message": "Backup age exceeded warning threshold.",
                    "value": backup_age,
                    "threshold": limits["backup_age_hours_warning"],
                }
            )

    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Modora alert thresholds from JSON.")
    parser.add_argument(
        "input_file",
        nargs="?",
        help="Path to JSON metrics file (reads stdin if omitted).",
    )
    args = parser.parse_args(argv)

    raw = Path(args.input_file).read_text(encoding="utf-8") if args.input_file else sys.stdin.read()
    payload = json.loads(raw)
    findings = evaluate_alerts(payload)
    print(json.dumps({"ok": len(findings) == 0, "findings": findings}, indent=2))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
