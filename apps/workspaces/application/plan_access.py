import hashlib
import json
from dataclasses import dataclass

from django.db import InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_event
from apps.workspaces.application.database import database_failure
from apps.workspaces.application.permissions import (
    lock_workspace,
    memberships_granting,
    owner_membership_for,
)
from apps.workspaces.application.ports import SettingsNotFound, StaleSettings, Unavailable
from apps.workspaces.domain.entitlements import (
    SERVICE_CATALOG,
    has_valid_unit_limit,
    is_known_module,
)
from apps.workspaces.domain.permissions import READ_SETTINGS, WRITE_SETTINGS
from apps.workspaces.domain.plan_access import (
    KNOWN_MODULES,
    build_module_access_item,
    build_plan_access_snapshot,
)
from apps.workspaces.models import Workspace, WorkspaceEntitlement


@dataclass(frozen=True)
class PlanAccessSnapshot:
    body: dict
    etag: str


class PlanAccessValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)


def _compute_etag(rows: list[tuple[str, bool, int | None]]) -> str:
    payload = json.dumps(sorted(rows), separators=(",", ":"), sort_keys=True)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f'"{digest}"'


class PlanAccessService:
    def __init__(self, current_account_id, locked_account_id, *, count_services=None):
        self._current_account_id = current_account_id
        self._locked_account_id = locked_account_id
        self._count_services = count_services

    def _service_usage(self, workspace_id) -> int:
        if self._count_services is None:
            return 0
        return int(self._count_services(workspace_id))

    def _build_snapshot(self, workspace_id) -> PlanAccessSnapshot:
        try:
            exists = Workspace.objects.filter(pk=workspace_id).exists()
            if not exists:
                raise SettingsNotFound
            entitlements = list(
                WorkspaceEntitlement.objects.filter(workspace_id=workspace_id).values_list(
                    "module_code", "is_enabled", "unit_limit"
                )
            )
            service_usage = self._service_usage(workspace_id)
        except (OperationalError, InterfaceError) as error:
            raise database_failure(error) from error

        by_code = {code: (enabled, limit) for code, enabled, limit in entitlements}
        rows = []
        items = []
        for code in KNOWN_MODULES:
            enabled, limit = by_code.get(code, (False, None))
            rows.append((code, bool(enabled), limit))
            items.append(
                build_module_access_item(
                    code,
                    is_enabled=bool(enabled),
                    unit_limit=limit,
                    current_usage=service_usage if code == SERVICE_CATALOG else None,
                )
            )
        etag = _compute_etag(rows)
        version = etag.strip('"')
        body = build_plan_access_snapshot(workspace_id, items, version=version)
        return PlanAccessSnapshot(body=body, etag=etag)

    def read(self, session_token, workspace_id) -> PlanAccessSnapshot:
        try:
            account_id = self._current_account_id(session_token)
            allowed = memberships_granting(account_id, workspace_id, READ_SETTINGS).exists()
        except (OperationalError, InterfaceError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error
        if not allowed:
            raise SettingsNotFound
        return self._build_snapshot(workspace_id)

    def read_by_credential(self, workspace_id) -> PlanAccessSnapshot:
        return self._build_snapshot(workspace_id)

    def update_module_enabled(
        self,
        session_token,
        workspace_id,
        *,
        module_code: str,
        is_enabled: bool,
        expected_etag: str,
        request_id,
    ) -> PlanAccessSnapshot:
        if not is_known_module(module_code):
            raise PlanAccessValidation([("module_code", "invalid")])
        if type(is_enabled) is not bool:
            raise PlanAccessValidation([("is_enabled", "invalid")])

        try:
            with transaction.atomic():
                account_id = self._locked_account_id(session_token)
                if not lock_workspace(workspace_id):
                    raise SettingsNotFound
                actor_membership_id = owner_membership_for(
                    account_id, workspace_id, WRITE_SETTINGS, lock=True
                )
                if actor_membership_id is None:
                    raise SettingsNotFound

                entitlements = list(
                    WorkspaceEntitlement.objects.select_for_update()
                    .filter(workspace_id=workspace_id)
                    .values_list("module_code", "is_enabled", "unit_limit")
                )
                by_code = {code: (enabled, limit) for code, enabled, limit in entitlements}
                rows = [
                    (
                        code,
                        bool(by_code.get(code, (False, None))[0]),
                        by_code.get(code, (False, None))[1],
                    )
                    for code in KNOWN_MODULES
                ]
                current_etag = _compute_etag(rows)
                if expected_etag != current_etag:
                    raise StaleSettings

                _, current_limit = by_code.get(module_code, (False, None))
                if is_enabled and not has_valid_unit_limit(module_code, current_limit):
                    raise PlanAccessValidation([("unit_limit", "required")])

                WorkspaceEntitlement.objects.update_or_create(
                    workspace_id=workspace_id,
                    module_code=module_code,
                    defaults={"is_enabled": is_enabled, "unit_limit": current_limit},
                )
                record_event(
                    workspace_id=workspace_id,
                    event_type="workspace.plan_access_updated",
                    occurred_at=timezone.now(),
                    request_id=request_id,
                    actor_type="membership",
                    actor_id=actor_membership_id,
                    data={
                        "module_code": module_code,
                        "is_enabled": is_enabled,
                    },
                )
        except (OperationalError, InterfaceError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, (OperationalError, InterfaceError)):
                raise database_failure(error.__cause__) from error
            raise Unavailable from error

        return self._build_snapshot(workspace_id)
