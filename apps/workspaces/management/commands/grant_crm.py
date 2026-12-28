from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from apps.workspaces.application.entitlements import grant_crm


class Command(BaseCommand):
    help = "Enable CRM for an existing workspace."

    def add_arguments(self, parser):
        parser.add_argument("workspace_id", type=UUID)

    def handle(self, **options):
        if not grant_crm(options["workspace_id"]):
            raise CommandError("Workspace not found.")
        self.stdout.write("CRM enabled.")
