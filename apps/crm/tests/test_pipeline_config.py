from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.crm.application.authority import DealAuthority
from apps.crm.application.pipeline import PipelineService, StageOccupied
from apps.crm.application.ports import (
    LeadActorContext,
    LeadAdmissionDecision,
    LeadNotFound,
    LeadPreconditionRequired,
    LeadSessionActor,
    LeadValidation,
    StaleLead,
    Unavailable,
)
from apps.crm.domain.pipeline import default_stages
from apps.crm.models import Deal, Lead, Pipeline, PipelineStage
from apps.integrations.application.idempotency import IdempotencyKeyReused, IdempotencyService
from apps.integrations.models import Event, IdempotencyRecord
from apps.workspaces.application.entitlements import grant_crm
from apps.workspaces.application.permissions import WORKSPACE_WIDE_SCOPE
from apps.workspaces.models import WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service


class Admission:
    def admit(self, *args):
        return LeadAdmissionDecision(True)


def default_input():
    keys = ("code", "label_en", "label_ar", "state", "position")
    return [
        dict((key, row[key]) for key in keys) for row in default_stages() if row["kind"] == "open"
    ]


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class PipelineConfigTests(TestCase):
    def setUp(self):
        _, token, _ = make_account()
        self.workspace_id = (
            service()
            .create(token, "Clinic", "en", "pipeline-workspace", "local", str(uuid4()))
            .body["id"]
        )
        grant_crm(self.workspace_id)
        self.actor = LeadSessionActor(token, "local")
        self.pipeline = PipelineService(DealAuthority(), Admission(), IdempotencyService())

    def save(self, stages, *, key="pipeline-1", etag='"v0"'):
        return self.pipeline.update(
            self.actor,
            self.workspace_id,
            {"stages": stages},
            expected_etag=etag,
            idempotency_key=key,
            request_id=uuid4(),
        )

    def test_virtual_read_noop_and_material_save_replay(self):
        result = self.pipeline.read(self.actor, self.workspace_id)
        self.assertEqual(result.etag, '"v0"')
        self.assertEqual(result.body, {"version": 0, "stages": default_stages()})
        self.assertFalse(Pipeline.objects.exists())
        saved, replayed = self.save(default_input(), key="noop")
        self.assertFalse(replayed)
        self.assertEqual(saved.etag, '"v0"')
        self.assertFalse(Pipeline.objects.exists())
        changed = default_input()
        changed[0]["label_en"] = "  New name  "
        first, replayed = self.save(changed)
        self.assertFalse(replayed)
        self.assertEqual(first.body, {"version": 1})
        self.assertEqual(first.etag, '"v1"')
        replay, replayed = self.save(list(reversed(changed)))
        self.assertTrue(replayed)
        self.assertEqual(replay, first)
        self.assertEqual(Pipeline.objects.count(), 1)
        self.assertEqual(PipelineStage.objects.count(), 5)
        self.assertEqual(
            Event.objects.filter(type="pipeline.updated").get().data,
            {"object": "pipeline", "version": 1, "changed_fields": ["labels"]},
        )
        audit = WorkspaceAuditEntry.objects.get(action="pipeline.updated")
        self.assertEqual(audit.changed_fields["changed_fields"], ["labels"])
        self.assertNotIn("New name", str(audit.changed_fields))
        with self.assertRaises(IdempotencyKeyReused):
            self.save(default_input())
        with self.assertRaises(StaleLead):
            self.save(changed, key="fresh")

    def test_bad_preconditions_and_validation_do_not_persist(self):
        with self.assertRaises(LeadPreconditionRequired):
            self.save(default_input(), etag=None)
        for tag in ('W/"v0"', "*", '"v01"'):
            with self.subTest(tag=tag), self.assertRaises(LeadValidation):
                self.save(default_input(), etag=tag)
        invalid = [
            default_input()[:-1],
            default_input() + [default_input()[0]],
            [x | {"state": "archived", "position": None} for x in default_input()],
            [default_input()[0] | {"state": []}, *default_input()[1:]],
            [default_input()[0] | {"position": True}, *default_input()[1:]],
        ]
        for stages in invalid:
            with self.subTest(stages=stages), self.assertRaises(LeadValidation):
                self.save(stages, key=str(uuid4()))
        self.assertFalse(Pipeline.objects.exists())
        self.assertFalse(IdempotencyRecord.objects.filter(operation="crm.pipeline.update").exists())

    def test_read_captures_pipeline_version_and_stages_in_one_statement(self):
        changed = default_input()
        changed[0]["label_en"] = "Atomic snapshot"
        self.save(changed)
        context = LeadActorContext("member", uuid4(), WORKSPACE_WIDE_SCOPE)
        with (
            patch.object(self.pipeline.authority, "authorize", return_value=context),
            self.assertNumQueries(1),
        ):
            snapshot = self.pipeline.read(self.actor, self.workspace_id)
        self.assertEqual(snapshot.etag, '"v1"')
        self.assertEqual(snapshot.body["version"], 1)
        self.assertEqual(snapshot.body["stages"][0]["label_en"], "Atomic snapshot")

    def test_occupied_archive_restore_and_workspace_isolation(self):
        changed = default_input()
        changed[0]["label_en"] = "Changed"
        self.save(changed)
        now = timezone.now()
        lead = Lead.objects.create(
            workspace_id=self.workspace_id,
            full_name="Private",
            email="lead@example.test",
            source="manual",
            created_at=now,
            updated_at=now,
        )
        stage = PipelineStage.objects.get(pipeline_id=self.workspace_id, code="qualified")
        Deal.objects.create(
            workspace_id=self.workspace_id,
            lead=lead,
            title="Private",
            stage=stage,
            created_at=now,
            updated_at=now,
        )
        archived = [
            changed[0] | {"state": "archived", "position": None},
            changed[1] | {"position": 0},
            changed[2] | {"position": 1},
        ]
        with self.assertRaises(StageOccupied) as exc:
            self.save(archived, key="occupied", etag='"v1"')
        self.assertEqual(exc.exception.stage_code, "qualified")
        Deal.objects.update(
            stage=PipelineStage.objects.get(pipeline_id=self.workspace_id, code="proposal")
        )
        saved, _ = self.save(archived, key="archive", etag='"v1"')
        self.assertEqual(saved.etag, '"v2"')
        restored = [
            archived[0] | {"state": "active", "position": 0, "label_en": "Restored"},
            archived[1] | {"position": 1},
            archived[2] | {"position": 2},
        ]
        saved, _ = self.save(restored, key="restore", etag='"v2"')
        self.assertEqual(saved.etag, '"v3"')
        _, other_token, _ = make_account()
        other = (
            service()
            .create(other_token, "Other", "en", "other-pipeline", "local", str(uuid4()))
            .body["id"]
        )
        grant_crm(other)
        with self.assertRaises(LeadNotFound):
            self.pipeline.read(self.actor, other)
        self.assertEqual(
            self.pipeline.read(LeadSessionActor(other_token, "local"), other).body["version"], 0
        )

    def test_event_failure_rolls_back_rows_audit_and_receipt(self):
        changed = default_input()
        changed[0]["label_en"] = "Changed"
        with (
            patch(
                "apps.crm.application.pipeline.record_event", side_effect=DatabaseError("injected")
            ),
            self.assertRaises(Unavailable),
        ):
            self.save(changed)
        self.assertFalse(Pipeline.objects.exists())
        self.assertFalse(PipelineStage.objects.exists())
        self.assertFalse(WorkspaceAuditEntry.objects.filter(action="pipeline.updated").exists())
        self.assertFalse(IdempotencyRecord.objects.filter(operation="crm.pipeline.update").exists())
