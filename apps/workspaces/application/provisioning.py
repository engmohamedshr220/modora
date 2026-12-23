import hashlib
import json
from datetime import UTC

from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_workspace_created
from apps.workspaces.application.audit import record_workspace_creation
from apps.workspaces.application.database import database_failure
from apps.workspaces.application.permissions import memberships_granting
from apps.workspaces.application.ports import (
    AdmissionPort,
    AlreadyOwned,
    InProgress,
    KeyReused,
    LockPort,
    Provisioned,
    RateLimited,
    SettingsNotFound,
    Unavailable,
    WorkspaceValidation,
)
from apps.workspaces.domain.permissions import READ_SETTINGS
from apps.workspaces.domain.provisioning import (
    CURRENCY,
    TIME_ZONE,
    InvalidWorkspace,
    validate_workspace,
)
from apps.workspaces.models import Membership, ProvisioningReceipt, Workspace


def timestamp(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def workspace_body(workspace):
    return {
        "id": str(workspace.pk),
        "name": workspace.name,
        "default_locale": workspace.default_locale,
        "currency": workspace.currency,
        "time_zone": workspace.time_zone,
        "created_at": timestamp(workspace.created_at),
        "updated_at": timestamp(workspace.updated_at),
    }


def command_fingerprint(command):
    canonical = json.dumps(
        {"name": command.name, "default_locale": command.default_locale},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(f"POST\n/v1/workspaces\n{canonical}".encode()).hexdigest()


def owned_workspace(account_id):
    workspace = Workspace.objects.filter(owner_id=account_id).first()
    return workspace_body(workspace) if workspace else None


def read_owned_workspace(token, current_account_id):
    try:
        account_id = current_account_id(token)
        membership = memberships_granting(account_id, OuterRef("pk"), READ_SETTINGS)
        workspace = (
            Workspace.objects.filter(owner_id=account_id)
            .annotate(has_owner_access=Exists(membership))
            .first()
        )
        if workspace and not workspace.has_owner_access:
            raise SettingsNotFound
        return workspace_body(workspace) if workspace else None
    except (DatabaseError, DependencyUnavailable) as error:
        raise Unavailable from error


def constraint_name(error):
    return getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)


class ProvisioningService:
    def __init__(
        self, current_account_id, locked_account_id, admission: AdmissionPort, locks: LockPort
    ):
        self.current_account_id = current_account_id
        self.locked_account_id = locked_account_id
        self.admission = admission
        self.locks = locks

    def create(self, token, name, default_locale, key, source, request_id):
        try:
            account_id = self.current_account_id(token)
            command = validate_workspace(name, default_locale)
            fingerprint = command_fingerprint(command)
            key_digest = hashlib.sha256(key.encode("ascii")).hexdigest()
            admission = self.admission.admit(account_id, source)
            if not admission.allowed:
                raise RateLimited(admission.retry_after)
            for attempt in range(2):
                try:
                    with transaction.atomic(durable=True):
                        if not self.locks.try_attempt(account_id, key_digest):
                            raise InProgress
                        self.locks.set_timeout()
                        if self.locked_account_id(token) != account_id:
                            from apps.identity.application.ports import AuthenticationRequired

                            raise AuthenticationRequired
                        receipt = ProvisioningReceipt.objects.filter(
                            account_id=account_id, workspace__owner_id=account_id
                        ).first()
                        if receipt and receipt.key_digest == key_digest:
                            if receipt.fingerprint != fingerprint:
                                raise KeyReused
                            return Provisioned(receipt.response_body, replayed=True)
                        if owned_workspace(account_id):
                            raise AlreadyOwned
                        now = timezone.now()
                        workspace = Workspace.objects.create(
                            owner_id=account_id,
                            name=command.name,
                            default_locale=command.default_locale,
                            currency=CURRENCY,
                            time_zone=TIME_ZONE,
                            created_at=now,
                            updated_at=now,
                        )
                        member = Membership.objects.create(
                            workspace=workspace,
                            user_id=account_id,
                            role="owner",
                            status="active",
                            created_at=now,
                            updated_at=now,
                        )
                        record_workspace_created(
                            workspace_id=workspace.pk,
                            membership_id=member.pk,
                            updated_at=now,
                            request_id=request_id,
                        )
                        record_workspace_creation(workspace, member, request_id=request_id)
                        body = workspace_body(workspace)
                        ProvisioningReceipt.objects.create(
                            account_id=account_id,
                            workspace=workspace,
                            key_digest=key_digest,
                            fingerprint=fingerprint,
                            response_body=body,
                            created_at=now,
                        )
                        result = Provisioned(body)
                    return result
                except IntegrityError as error:
                    if constraint_name(error) != "workspace_unique_owner" or attempt:
                        raise
            raise RuntimeError("Unreachable provisioning state")
        except InvalidWorkspace as error:
            raise WorkspaceValidation(error.field, error.code) from error
        except IntegrityError:
            raise
        except DatabaseError as error:
            raise database_failure(error) from error
        except DependencyUnavailable as error:
            if isinstance(error.__cause__, DatabaseError):
                raise database_failure(error.__cause__) from error
            raise Unavailable from error
