#!/usr/bin/env python3
"""Read-only release readiness preflight for Modora P5."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

REQUIRED_SPEC_DIRS = (
    "041-daily-bookings-dashboard",
    "042-plan-access-limits",
    "043-support-admin-audit",
    "044-landing-page-waitlist",
    "045-onboarding-booking-metrics",
    "046-ops-backup-restore-rollback",
    "047-solo-appointment-e2e",
    "048-production-release-health",
)

REQUIRED_SPEC_FILES = ("spec.md", "plan.md", "tasks.md")

REQUIRED_OPS_SCRIPTS = (
    "backup_postgres.sh",
    "restore_postgres.sh",
    "rollback_release.sh",
)

REQUIRED_DOCS = ("docs/operations.md",)


def check_readiness(root: Path = REPO_ROOT) -> list[str]:
    missing: list[str] = []

    for spec_dir in REQUIRED_SPEC_DIRS:
        base = root / "specs" / spec_dir
        for filename in REQUIRED_SPEC_FILES:
            if not (base / filename).is_file():
                missing.append(f"specs/{spec_dir}/{filename}")

    for script_name in REQUIRED_OPS_SCRIPTS:
        script_path = root / "scripts" / "ops" / script_name
        if not script_path.is_file():
            missing.append(f"scripts/ops/{script_name}")

    for doc_rel in REQUIRED_DOCS:
        if not (root / doc_rel).is_file():
            missing.append(doc_rel)

    return missing


def main() -> int:
    missing = check_readiness()
    print(
        json.dumps(
            {
                "ok": len(missing) == 0,
                "checked_specs": len(REQUIRED_SPEC_DIRS),
                "checked_ops_scripts": len(REQUIRED_OPS_SCRIPTS),
                "missing": missing,
            },
            indent=2,
        )
    )
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
