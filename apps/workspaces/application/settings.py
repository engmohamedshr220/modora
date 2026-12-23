from dataclasses import dataclass
from datetime import timedelta

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.events import record_workspace_updated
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
