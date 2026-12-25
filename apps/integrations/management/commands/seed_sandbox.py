import hashlib
import json
import os
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.identity.models import PlatformAccount
from apps.integrations.application.events import record_workspace_updated
from apps.integrations.infrastructure.credentials import CredentialTokens
from apps.integrations.models import ApiCredential, CredentialLifecycleEntry
from apps.workspaces.models import Membership, Workspace


class Command(BaseCommand):
    help = "Seed an isolated synthetic sandbox workspace and one-time API credential."

    def add_arguments(self, parser):
        parser.add_argument(
            "--with-sample-event",
            action="store_true",
            help="Also persist a sample workspace.updated event for the sandbox workspace.",
        )
        parser.add_argument(
            "--json",
            action="store_true",
            dest="as_json",
            help="Emit machine-readable JSON output.",
        )

    def handle(self, *args, **options):
        enabled = os.environ.get("MODORA_SANDBOX_ENABLED") == "1" or bool(
            getattr(settings, "MODORA_SANDBOX_ENABLED", False)
        )
        if not enabled:
            raise CommandError(
                "Sandbox seeding is disabled. Set MODORA_SANDBOX_ENABLED=1 in a non-production environment."
            )

        now = timezone.now()
        suffix = secrets.token_hex(6)
        email = f"sandbox-{suffix}@sandbox.modora.invalid"
        token, token_digest = CredentialTokens().create()

        with transaction.atomic():
            user = get_user_model().objects.create(username=f"sandbox-{suffix}")
            account = PlatformAccount.objects.create(
                credential=user,
                email=email,
                canonical_email=email,
                verified_at=now,
                created_at=now,
                updated_at=now,
            )
            workspace = Workspace.objects.create(
                owner=account,
                name=f"Sandbox Workspace {suffix}",
                default_locale="en",
                currency="EGP",
                time_zone="Africa/Cairo",
                created_at=now,
                updated_at=now,
            )
            membership = Membership.objects.create(
                workspace=workspace,
                user=account,
                role="owner",
                status="active",
                created_at=now,
                updated_at=now,
            )
            credential = ApiCredential.objects.create(
                workspace=workspace,
                label="Sandbox Credential",
                scope_mask=3,
                secret_digest=token_digest,
                created_at=now,
                expires_at=now + timedelta(days=30),
            )
            key_digest = hashlib.sha256(f"seed:{credential.id}".encode("ascii")).hexdigest()
            fingerprint = hashlib.sha256(f"seed-fp:{credential.id}".encode("ascii")).hexdigest()
            CredentialLifecycleEntry.objects.create(
                workspace=workspace,
                actor_account_id=account.id,
                actor_membership_id=membership.id,
                action="issued",
                credential=credential,
                previous_credential=None,
                occurred_at=now,
                request_id=None,
                key_digest=key_digest,
                fingerprint=fingerprint,
            )
            event_id = None
            if options["with_sample_event"]:
                event = record_workspace_updated(
                    workspace_id=workspace.id,
                    membership_id=membership.id,
                    updated_at=now,
                    request_id=None,
                    defaults={
                        "default_locale": workspace.default_locale,
                        "currency": workspace.currency,
                        "time_zone": workspace.time_zone,
                    },
                )
                event_id = str(event.id)

        result = {
            "account_email": email,
            "workspace_id": str(workspace.id),
            "credential_id": str(credential.id),
            "scopes": ["workspace_settings:read", "workspace_settings:write"],
            "token": token,
            "sample_event_id": event_id,
        }
        if options["as_json"]:
            self.stdout.write(json.dumps(result))
        else:
            self.stdout.write(f"Sandbox workspace: {result['workspace_id']}")
            self.stdout.write(f"Owner account: {result['account_email']}")
            self.stdout.write(f"Credential ID: {result['credential_id']}")
            self.stdout.write(f"Bearer token (shown once): {result['token']}")
            if event_id:
                self.stdout.write(f"Sample event ID: {event_id}")
