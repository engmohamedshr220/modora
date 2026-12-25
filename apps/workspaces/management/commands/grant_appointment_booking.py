from uuid import UUID

from django.core.management.base import BaseCommand, CommandError

from apps.workspaces.application.entitlements import grant_appointment_booking


class Command(BaseCommand):
    help = "Enable appointment booking for an existing workspace."

    def add_arguments(self, parser):
        parser.add_argument("workspace_id", type=UUID)

    def handle(self, **options):
        if not grant_appointment_booking(options["workspace_id"]):
            raise CommandError("Workspace not found.")
        self.stdout.write("Appointment booking enabled.")
