"""Application use cases for owner-scoped audit reads and audited support inspection."""

from __future__ import annotations

from uuid import UUID

from django.db import DatabaseError, InterfaceError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.workspaces.application.database import database_failure
from apps.workspaces.application.permissions import owner_membership_for
from apps.workspaces.domain.permissions import READ_SETTINGS
from apps.workspaces.domain.support_access import (
    DEFAULT_PAGE_LIMIT,
    SUPPORT_ACCESS_INSPECTED,
    build_support_summary,
    decode_audit_cursor,
    encode_audit_cursor,
    normalize_page_limit,
    redact_audit_entry,
    redact_text,
    validate_audit_action,
    validate_inspection_reason,
    validate_inspection_scope,
)
from apps.workspaces.models import (
    Workspace,
    WorkspaceAuditEntry,
    WorkspaceEntitlement,
    WorkspaceOnboarding,
)


class SupportAccessDenied(Exception):
    """Caller is not authorized to access this workspace's audit or support surface."""


class SupportAccessValidation(Exception):
    """Invalid filter, pagination parameter, inspection scope, or reason."""

    def __init__(self, errors: list[tuple[str, str]]):
        self.errors = errors
        super().__init__("Support access validation failed.")


class SupportAccessService:
    """Fail-closed owner-scoped audit log reader and audited read-only inspector."""

    def __init__(self, current_account_id):
        self._current_account_id = current_account_id

    def list_audit_entries(
        self,
        session_token: str | None,
        workspace_id: UUID,
        *,
        action: str | None = None,
        limit: int | str | None = DEFAULT_PAGE_LIMIT,
        cursor: str | None = None,
    ) -> dict:
        account_id = self._current_account_id(session_token)
        errors: list[tuple[str, str]] = []
        try:
            clean_action = validate_audit_action(action)
        except ValueError:
            clean_action = None
            errors.append(("action", "invalid"))
        try:
            clean_limit = normalize_page_limit(limit)
        except ValueError:
            clean_limit = DEFAULT_PAGE_LIMIT
            errors.append(("limit", "invalid"))
        try:
            decoded_cursor = decode_audit_cursor(cursor)
        except ValueError:
            decoded_cursor = None
            errors.append(("cursor", "invalid"))
        if errors:
            raise SupportAccessValidation(errors)

        try:
            membership_id = owner_membership_for(account_id, workspace_id, READ_SETTINGS)
            if membership_id is None:
                raise SupportAccessDenied()

            queryset = WorkspaceAuditEntry.objects.filter(workspace_id=workspace_id).only(
                "id",
                "action",
                "actor_membership_id",
                "occurred_at",
                "request_id",
                "changed_fields",
            )
            if clean_action is not None:
                queryset = queryset.filter(action=clean_action)
            if decoded_cursor is not None:
                cursor_time, cursor_id = decoded_cursor
                queryset = queryset.filter(
                    Q(occurred_at__lt=cursor_time) | Q(occurred_at=cursor_time, id__lt=cursor_id)
                )

            rows = list(queryset.order_by("-occurred_at", "-id")[: clean_limit + 1])
        except (DatabaseError, InterfaceError) as error:
            raise database_failure(error) from error

        has_more = len(rows) > clean_limit
        page_rows = rows[:clean_limit]
        next_cursor = (
            encode_audit_cursor(page_rows[-1].occurred_at, page_rows[-1].id)
            if has_more and page_rows
            else None
        )
        return {
            "results": [
                redact_audit_entry(
                    entry_id=row.id,
                    action=row.action,
                    actor_membership_id=row.actor_membership_id,
                    occurred_at=row.occurred_at,
                    request_id=row.request_id,
                    changed_fields=row.changed_fields,
                )
                for row in page_rows
            ],
            "next_cursor": next_cursor,
            "has_more": has_more,
            "limit": clean_limit,
        }

    def inspect_workspace(
        self,
        session_token: str | None,
        workspace_id: UUID,
        *,
        scope: object,
        reason: object,
        request_id: str | None,
    ) -> dict:
        account_id = self._current_account_id(session_token)
        errors: list[tuple[str, str]] = []
        try:
            clean_scope = validate_inspection_scope(scope)
        except ValueError:
            clean_scope = ""
            errors.append(("scope", "invalid"))
        try:
            clean_reason = validate_inspection_reason(reason)
        except ValueError:
            clean_reason = ""
            errors.append(("reason", "invalid"))
        if errors:
            raise SupportAccessValidation(errors)

        now = timezone.now()
        try:
            parsed_request_id = UUID(request_id) if request_id else None
        except ValueError:
            parsed_request_id = None

        try:
            with transaction.atomic():
                membership_id = owner_membership_for(
                    account_id, workspace_id, READ_SETTINGS, lock=True
                )
                if membership_id is None:
                    raise SupportAccessDenied()

                summary = self._read_scope_summary(workspace_id, clean_scope)
                audit_entry = WorkspaceAuditEntry.objects.create(
                    workspace_id=workspace_id,
                    action=SUPPORT_ACCESS_INSPECTED,
                    actor_membership_id=membership_id,
                    occurred_at=now,
                    request_id=parsed_request_id,
                    changed_fields={
                        "scope": clean_scope,
                        "reason_redacted": redact_text(clean_reason),
                        "reason_length": len(clean_reason),
                    },
                )
        except (DatabaseError, InterfaceError) as error:
            raise database_failure(error) from error

        return {
            "audit_entry_id": str(audit_entry.id),
            "workspace_id": str(workspace_id),
            "scope": clean_scope,
            "inspected_at": now.isoformat(),
            "summary": summary,
        }

    @staticmethod
    def _read_scope_summary(workspace_id: UUID, scope: str) -> dict:
        if scope == "workspace_settings":
            row = (
                Workspace.objects.filter(pk=workspace_id)
                .values("id", "default_locale", "currency", "time_zone", "updated_at")
                .first()
            )
            if row is None:
                raise SupportAccessDenied()
            return build_support_summary(
                scope,
                {
                    "workspace_id": str(row["id"]),
                    "default_locale": row["default_locale"],
                    "currency": row["currency"],
                    "time_zone": row["time_zone"],
                    "updated_at": row["updated_at"].isoformat(),
                },
            )
        if scope == "entitlements":
            modules = list(
                WorkspaceEntitlement.objects.filter(workspace_id=workspace_id)
                .order_by("module_code")
                .values("module_code", "is_enabled", "unit_limit")
            )
            return build_support_summary(
                scope, {"workspace_id": str(workspace_id), "modules": modules}
            )
        if scope == "audit_history":
            qs = WorkspaceAuditEntry.objects.filter(workspace_id=workspace_id)
            count = qs.count()
            latest = (
                qs.order_by("-occurred_at", "-id").values_list("occurred_at", flat=True).first()
            )
            return build_support_summary(
                scope,
                {
                    "workspace_id": str(workspace_id),
                    "entry_count": count,
                    "latest_occurred_at": latest.isoformat() if latest is not None else None,
                },
            )
        onboarding = (
            WorkspaceOnboarding.objects.filter(workspace_id=workspace_id)
            .values("status", "current_step", "version")
            .first()
        )
        return build_support_summary(
            scope,
            {
                "workspace_id": str(workspace_id),
                "status": onboarding["status"] if onboarding else None,
                "current_step": onboarding["current_step"] if onboarding else None,
                "version": onboarding["version"] if onboarding else 0,
            },
        )
