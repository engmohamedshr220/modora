import hashlib
import json
import re
from functools import wraps

from django.db import DatabaseError, InterfaceError, transaction
from django.db.models import Q

from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialConflict,
    CredentialInvalid,
    CredentialKeyReused,
    CredentialMetadata,
    CredentialNotFound,
    CredentialPage,
    CredentialRateLimited,
    CredentialResult,
    CredentialUnavailable,
)
from apps.integrations.domain.credentials import (
    LIFETIME,
    credential_status,
    mask_scopes,
    normalize_label,
    scope_mask,
)
from apps.integrations.models import ApiCredential, CredentialLifecycleEntry

KEY = re.compile(r"[!-~]{1,255}", re.ASCII)


def map_dependencies(method):
    @wraps(method)
    def wrapped(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except AuthenticationRequired as error:
            raise CredentialAuthenticationRequired from error
        except (DatabaseError, InterfaceError, DependencyUnavailable) as error:
            raise CredentialUnavailable from error

    return wrapped


def metadata(row, now):
    return CredentialMetadata(
        id=row.pk,
        workspace_id=row.workspace_id,
        label=row.label,
        scopes=mask_scopes(row.scope_mask),
        status=credential_status(row.revoked_at, row.expires_at, now),
        created_at=row.created_at,
        updated_at=row.revoked_at or row.created_at,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
    )


def retry_identity(key, route, payload):
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise CredentialInvalid("idempotency_key")
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return (
        hashlib.sha256(key.encode("ascii")).hexdigest(),
        hashlib.sha256(f"POST\n{route}\n{canonical}".encode()).hexdigest(),
    )


def boundary(created_at, identifier, *, after):
    comparison = "gt" if after else "lt"
    return Q(**{f"created_at__{comparison}": created_at}) | Q(
        created_at=created_at, **{f"id__{comparison}": identifier}
    )


class CredentialManagement:
    def __init__(
        self,
        current_account_id,
        locked_account_id,
        owner_membership,
        admission,
        tokens,
        cursors,
        clock,
        set_timeout,
    ):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.owner_membership = owner_membership
        self.admission = admission
        self.tokens = tokens
        self.cursors = cursors
        self.clock = clock
        self.set_timeout = set_timeout

    def _owner(self, token, workspace_id):
        account = self.current_account_id(token)
        if self.owner_membership(account, workspace_id) is None:
            raise CredentialNotFound
        return account

    def _lock_owner(self, token, workspace_id, account):
        self.set_timeout()
        if self.locked_account_id(token) != account:
            raise CredentialAuthenticationRequired
        member = self.owner_membership(account, workspace_id, lock=True)
        if member is None:
            raise CredentialNotFound
        return member

    def _admit(self, group, account, workspace_id, source):
        result = self.admission.admit(
            group, account_workspace=f"{account}:{workspace_id}", source=source
        )
        if not result.allowed:
            raise CredentialRateLimited(result.retry_after)

    def _target(self, workspace_id, identifier):
        row = ApiCredential.objects.filter(workspace_id=workspace_id, pk=identifier).first()
        if row is None:
            raise CredentialNotFound
        return row

    def _retry(self, workspace_id, account, action, key_digest, fingerprint):
        entry = CredentialLifecycleEntry.objects.filter(
            workspace_id=workspace_id,
            actor_account_id=account,
            action=action,
            key_digest=key_digest,
        ).first()
        if entry is None:
            return None
        if entry.fingerprint != fingerprint:
            raise CredentialKeyReused
        return self._target(workspace_id, entry.credential_id)

    def _mint(self, workspace_id, label, mask, now):
        secret, digest = self.tokens.create()
        row = ApiCredential.objects.create(
            workspace_id=workspace_id,
            label=label,
            scope_mask=mask,
            secret_digest=digest,
            created_at=now,
            expires_at=now + LIFETIME,
        )
        return row, secret

    def _append(
        self,
        workspace_id,
        account,
        member,
        action,
        row,
        now,
        request_id,
        previous=None,
        key_digest=None,
        fingerprint=None,
    ):
        if row.workspace_id != workspace_id or (
            previous is not None and previous.workspace_id != workspace_id
        ):
            raise CredentialNotFound
        CredentialLifecycleEntry.objects.create(
            workspace_id=workspace_id,
            actor_account_id=account,
            actor_membership_id=member,
            action=action,
            credential=row,
            previous_credential=previous,
            occurred_at=now,
            request_id=request_id,
            key_digest=key_digest,
            fingerprint=fingerprint,
        )

    @map_dependencies
    def list_credentials(self, token, workspace_id, source, *, limit=25, cursor=None):
        account = self._owner(token, workspace_id)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise CredentialInvalid("limit")
        direction = "next"
        query = ApiCredential.objects.filter(workspace_id=workspace_id)
        if cursor is not None:
            try:
                direction, at, identifier = self.cursors.decode(cursor, workspace_id)
            except ValueError as error:
                raise CredentialInvalid("cursor") from error
            query = query.filter(boundary(at, identifier, after=direction == "next"))
        self._admit("list", account, workspace_id, source)
        order = ("created_at", "id") if direction == "next" else ("-created_at", "-id")
        rows = list(query.order_by(*order)[: limit + 1])
        more = len(rows) > limit
        rows = rows[:limit]
        if direction == "previous":
            rows.reverse()
        next_cursor = previous_cursor = None
        if rows:
            first, last = rows[0], rows[-1]
            scoped = ApiCredential.objects.filter(workspace_id=workspace_id)
            has_next = (
                more
                if direction == "next"
                else scoped.filter(boundary(last.created_at, last.pk, after=True)).exists()
            )
            has_previous = (
                more
                if direction == "previous"
                else (
                    cursor is not None
                    and scoped.filter(boundary(first.created_at, first.pk, after=False)).exists()
                )
            )
            if has_next:
                next_cursor = self.cursors.encode(workspace_id, "next", last.created_at, last.pk)
            if has_previous:
                previous_cursor = self.cursors.encode(
                    workspace_id, "previous", first.created_at, first.pk
                )
        now = self.clock()
        return CredentialPage(
            tuple(metadata(row, now) for row in rows), next_cursor, previous_cursor
        )

    @map_dependencies
    def issue_credential(self, token, workspace_id, source, *, label, scopes, key, request_id):
        account = self._owner(token, workspace_id)
        try:
            label = normalize_label(label)
        except ValueError as error:
            raise CredentialInvalid("label") from error
        try:
            mask = scope_mask(scopes)
        except ValueError as error:
            raise CredentialInvalid("scopes") from error
        key_digest, fingerprint = retry_identity(
            key, "/v1/api_credentials", {"label": label, "scopes": mask_scopes(mask)}
        )
        self._admit("mutate", account, workspace_id, source)
        with transaction.atomic(durable=True):
            member = self._lock_owner(token, workspace_id, account)
            existing = self._retry(workspace_id, account, "issued", key_digest, fingerprint)
            now = self.clock()
            if existing:
                return CredentialResult(metadata(existing, now), replayed=True)
            row, secret = self._mint(workspace_id, label, mask, now)
            self._append(
                workspace_id,
                account,
                member,
                "issued",
                row,
                now,
                request_id,
                key_digest=key_digest,
                fingerprint=fingerprint,
            )
            result = CredentialResult(metadata(row, now), secret)
        return result

    @map_dependencies
    def rotate_credential(self, token, workspace_id, identifier, source, *, key, request_id):
        account = self._owner(token, workspace_id)
        key_digest, fingerprint = retry_identity(
            key, f"/v1/api_credentials/{identifier}/rotate", {}
        )
        self._admit("mutate", account, workspace_id, source)
        with transaction.atomic(durable=True):
            member = self._lock_owner(token, workspace_id, account)
            existing = self._retry(workspace_id, account, "rotated", key_digest, fingerprint)
            now = self.clock()
            if existing:
                return CredentialResult(metadata(existing, now), replayed=True)
            old = self._target(workspace_id, identifier)
            if credential_status(old.revoked_at, old.expires_at, now) != "active":
                raise CredentialConflict
            old.revoked_at = now
            old.save(update_fields=["revoked_at"])
            row, secret = self._mint(workspace_id, old.label, old.scope_mask, now)
            self._append(
                workspace_id,
                account,
                member,
                "rotated",
                row,
                now,
                request_id,
                previous=old,
                key_digest=key_digest,
                fingerprint=fingerprint,
            )
            result = CredentialResult(metadata(row, now), secret)
        return result

    @map_dependencies
    def revoke_credential(self, token, workspace_id, identifier, source, *, request_id):
        account = self._owner(token, workspace_id)
        self._admit("revoke", account, workspace_id, source)
        with transaction.atomic(durable=True):
            member = self._lock_owner(token, workspace_id, account)
            row = self._target(workspace_id, identifier)
            now = self.clock()
            if credential_status(row.revoked_at, row.expires_at, now) == "active":
                row.revoked_at = now
                row.save(update_fields=["revoked_at"])
                self._append(workspace_id, account, member, "revoked", row, now, request_id)
            result = metadata(row, now)
        return result
