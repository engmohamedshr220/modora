from dataclasses import dataclass
from datetime import timedelta

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_workspace_updated
from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
)
from apps.workspaces.application.audit import record_workspace_settings_change
from apps.workspaces.application.database import database_failure
from apps.workspaces.application.permissions import memberships_granting
from apps.workspaces.application.ports import (
    RateLimited,
    SettingsNotFound,
    SettingsValidation,
    StaleSettings,
    Unavailable,
)
from apps.workspaces.application.provisioning import workspace_body
from apps.workspaces.domain.permissions import READ_SETTINGS, WRITE_SETTINGS
from apps.workspaces.domain.settings import CHOICES, validate_settings
from apps.workspaces.models import Workspace


@dataclass(frozen=True)
class SettingsSnapshot:
    body: dict
    etag: str


def settings_snapshot(workspace):
    body = workspace_body(workspace)
    return SettingsSnapshot(body, f'"workspace-v1:{body["id"]}:{body["updated_at"]}"')


class SettingsService:
    def __init__(self, current_account_id, locked_account_id, admission, locks):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def read(self, token, workspace_id):
        try:
            account_id = self.current_account_id(token)
            member = (
                memberships_granting(account_id, workspace_id, READ_SETTINGS)
                .select_related("workspace")
                .first()
            )
            if member is None:
                raise SettingsNotFound
            return settings_snapshot(member.workspace)
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            raise Unavailable from error

    def update_workspace_settings(
        self, token, workspace_id, values, expected_etag, source, request_id
    ):
        try:
            account_id = self.current_account_id(token)
            if not memberships_granting(account_id, workspace_id, WRITE_SETTINGS).exists():
                raise SettingsNotFound
            if not values or set(values) - CHOICES.keys():
                raise SettingsValidation([("body", "invalid")])
            errors = validate_settings(values)
            if errors:
                raise SettingsValidation(errors)
            admission = self.admission.admit(account_id, workspace_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            with transaction.atomic(durable=True):
                self.locks.set_timeout()
                if self.locked_account_id(token) != account_id:
                    raise AuthenticationRequired
                workspace = (
                    Workspace.objects.select_for_update()
                    .filter(pk=workspace_id, owner_id=account_id)
                    .first()
                )
                if workspace is None:
                    raise SettingsNotFound
                member = (
                    memberships_granting(account_id, workspace_id, WRITE_SETTINGS)
                    .select_for_update(of=("self",))
                    .first()
                )
                if member is None:
                    raise SettingsNotFound
                snapshot = settings_snapshot(workspace)
                if expected_etag != snapshot.etag:
                    raise StaleSettings
                changes = {
                    field: value
                    for field, value in values.items()
                    if getattr(workspace, field) != value
                }
                if changes:
                    for field, value in changes.items():
                        setattr(workspace, field, value)
                    workspace.updated_at = max(
                        timezone.now(), workspace.updated_at + timedelta(microseconds=1)
                    )
                    workspace.save(update_fields=[*changes, "updated_at"])
                    snapshot = settings_snapshot(workspace)
                    record_workspace_updated(
                        workspace_id=workspace.pk,
                        membership_id=member.pk,
                        updated_at=workspace.updated_at,
                        request_id=request_id,
                        defaults=snapshot.body,
                    )
                    record_workspace_settings_change(
                        workspace, member, changed_fields=changes.keys(), request_id=request_id
                    )
            return snapshot
        except (OperationalError, InterfaceError) as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise database_failure(error.__cause__) from error
            raise Unavailable from error

    def read_by_credential(self, workspace_id):
        try:
            workspace = Workspace.objects.filter(pk=workspace_id).first()
            if workspace is None:
                raise SettingsNotFound
            return settings_snapshot(workspace)
        except DatabaseError as error:
            raise database_failure(error) from error

    def update_by_credential(
        self,
        credential_id,
        workspace_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ):
        try:
            if not values or set(values) - CHOICES.keys():
                raise SettingsValidation([("body", "invalid")])
            errors = validate_settings(values)
            if errors:
                raise SettingsValidation(errors)

            def _apply():
                self.locks.set_timeout()
                workspace = Workspace.objects.select_for_update().filter(pk=workspace_id).first()
                if workspace is None:
                    raise SettingsNotFound
                snapshot = settings_snapshot(workspace)
                if expected_etag != snapshot.etag:
                    raise StaleSettings
                changes = {
                    field: value
                    for field, value in values.items()
                    if getattr(workspace, field) != value
                }
                if changes:
                    for field, value in changes.items():
                        setattr(workspace, field, value)
                    workspace.updated_at = max(
                        timezone.now(), workspace.updated_at + timedelta(microseconds=1)
                    )
                    workspace.save(update_fields=[*changes, "updated_at"])
                    snapshot = settings_snapshot(workspace)
                    record_workspace_updated(
                        workspace_id=workspace.pk,
                        updated_at=workspace.updated_at,
                        request_id=request_id,
                        defaults=snapshot.body,
                        actor_type="api_credential",
                        actor_id=credential_id,
                    )
                return snapshot

            if idempotency_key is None:
                with transaction.atomic(durable=True):
                    return _apply(), False

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type="api_credential",
                caller_id=credential_id,
                operation="workspaces.settings.update",
                method="PATCH",
                route="/v1/workspaces/current",
            )
            outcome = IdempotencyService().run_atomic(
                scope,
                idempotency_key,
                {"values": values, "if_match": expected_etag},
                lambda: (200, {"body": (snap := _apply()).body, "etag": snap.etag}),
            )
            return SettingsSnapshot(outcome.body["body"], outcome.body["etag"]), outcome.replayed
        except (IdempotencyKeyInvalid, IdempotencyKeyReused, IdempotencyInProgress):
            raise
        except (OperationalError, InterfaceError) as error:
            raise database_failure(error) from error


def workspace_time_zone(workspace_id):
    """Read the current workspace timezone through the Workspaces boundary."""
    return Workspace.objects.values_list("time_zone", flat=True).get(pk=workspace_id)


def workspace_currency(workspace_id) -> str:
    """Read the current workspace currency code through the Workspaces boundary."""
    return Workspace.objects.values_list("currency", flat=True).get(pk=workspace_id)
