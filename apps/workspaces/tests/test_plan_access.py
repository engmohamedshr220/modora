import pytest

from apps.identity.application.ports import DependencyUnavailable
from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.workspaces.application.plan_access import PlanAccessService, PlanAccessValidation
from apps.workspaces.application.ports import SettingsNotFound, StaleSettings, Unavailable
from apps.workspaces.domain.entitlements import (
    APPOINTMENT_BOOKING,
    CRM,
    PROFESSIONAL_PROFILE,
    SERVICE_CATALOG,
)
from apps.workspaces.domain.plan_access import (
    COMMERCIAL_STATUS_PENDING,
    PLAN_TIER_STANDARD,
    build_module_access_item,
    build_plan_access_snapshot,
    compute_remaining_units,
    evaluate_usage_status,
)
from apps.workspaces.models import Membership, Workspace, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account


class TestPlanAccessDomain:
    def test_evaluate_usage_status_states(self):
        assert evaluate_usage_status(is_enabled=False, unit_limit=10, current_usage=0) == "disabled"
        assert (
            evaluate_usage_status(is_enabled=True, unit_limit=None, current_usage=5) == "unlimited"
        )
        assert evaluate_usage_status(is_enabled=True, unit_limit=10, current_usage=7) == "ok"
        assert (
            evaluate_usage_status(is_enabled=True, unit_limit=10, current_usage=8) == "near_limit"
        )
        assert evaluate_usage_status(is_enabled=True, unit_limit=10, current_usage=10) == "at_limit"
        assert (
            evaluate_usage_status(is_enabled=True, unit_limit=10, current_usage=11) == "over_limit"
        )

    def test_compute_remaining_units(self):
        assert compute_remaining_units(is_enabled=False, unit_limit=10, current_usage=2) is None
        assert compute_remaining_units(is_enabled=True, unit_limit=None, current_usage=2) is None
        assert compute_remaining_units(is_enabled=True, unit_limit=10, current_usage=3) == 7
        assert compute_remaining_units(is_enabled=True, unit_limit=10, current_usage=12) == 0

    def test_build_module_access_item_flags(self):
        item = build_module_access_item(
            SERVICE_CATALOG, is_enabled=True, unit_limit=5, current_usage=5
        )
        assert item["usage_status"] == "at_limit"
        assert item["remaining_units"] == 0
        assert item["limit_reached"] is True
        assert item["upgrade_needed"] is True

        disabled = build_module_access_item(APPOINTMENT_BOOKING, is_enabled=False, unit_limit=None)
        assert disabled["usage_status"] == "disabled"
        assert disabled["upgrade_needed"] is True
        crm = build_module_access_item(CRM, is_enabled=True, unit_limit=None)
        assert crm["usage_status"] == "unlimited"

    def test_build_plan_access_snapshot_deterministic_order(self):
        items = [
            build_module_access_item(APPOINTMENT_BOOKING, is_enabled=True, unit_limit=None),
            build_module_access_item(
                SERVICE_CATALOG, is_enabled=True, unit_limit=10, current_usage=2
            ),
            build_module_access_item(PROFESSIONAL_PROFILE, is_enabled=True, unit_limit=None),
        ]
        snapshot = build_plan_access_snapshot("ws-1", items)
        assert snapshot["plan_tier"] == PLAN_TIER_STANDARD
        assert snapshot["commercial_status"] == COMMERCIAL_STATUS_PENDING
        assert [m["module_code"] for m in snapshot["modules"]] == [
            PROFESSIONAL_PROFILE,
            SERVICE_CATALOG,
            APPOINTMENT_BOOKING,
        ]
        assert snapshot["limit_reached"] is False
        assert snapshot["upgrade_needed"] is False


@pytest.mark.django_db
class TestPlanAccessService:
    def _create_workspace(self, account):
        workspace = Workspace.objects.create(
            owner=account,
            name="Clinic A",
            default_locale="en",
            currency="USD",
            time_zone="UTC",
        )
        Membership.objects.create(
            workspace=workspace,
            user=account,
            role="owner",
            status="active",
        )
        WorkspaceEntitlement.objects.create(
            workspace=workspace, module_code=PROFESSIONAL_PROFILE, is_enabled=True, unit_limit=None
        )
        WorkspaceEntitlement.objects.create(
            workspace=workspace, module_code=SERVICE_CATALOG, is_enabled=True, unit_limit=5
        )
        WorkspaceEntitlement.objects.create(
            workspace=workspace, module_code=APPOINTMENT_BOOKING, is_enabled=False, unit_limit=None
        )
        return workspace

    def test_read_scoped_and_reports_service_usage(self):
        owner, token, _ = make_account()
        _, other_token, _ = make_account()
        workspace = self._create_workspace(owner)

        service = PlanAccessService(
            current_account_id, locked_account_id, count_services=lambda wid: 4
        )

        snapshot = service.read(token, workspace.pk)
        by_code = {m["module_code"]: m for m in snapshot.body["modules"]}
        assert by_code[CRM]["is_enabled"] is False
        assert by_code[CRM]["unit_limit"] is None
        assert by_code[SERVICE_CATALOG]["current_usage"] == 4
        assert by_code[SERVICE_CATALOG]["remaining_units"] == 1
        assert by_code[SERVICE_CATALOG]["usage_status"] == "near_limit"

        # Tenant isolation: another account cannot read
        with pytest.raises(SettingsNotFound):
            service.read(other_token, workspace.pk)

    def test_update_module_enabled_checks_etag_and_validates(self):
        owner, token, _ = make_account()
        workspace = self._create_workspace(owner)

        service = PlanAccessService(
            current_account_id, locked_account_id, count_services=lambda wid: 0
        )

        current = service.read(token, workspace.pk)
        with pytest.raises(StaleSettings):
            service.update_module_enabled(
                token,
                workspace.pk,
                module_code=APPOINTMENT_BOOKING,
                is_enabled=True,
                expected_etag='"stale"',
                request_id=None,
            )

        with pytest.raises(PlanAccessValidation):
            service.update_module_enabled(
                token,
                workspace.pk,
                module_code="unknown_module",
                is_enabled=True,
                expected_etag=current.etag,
                request_id=None,
            )

        updated = service.update_module_enabled(
            token,
            workspace.pk,
            module_code=APPOINTMENT_BOOKING,
            is_enabled=True,
            expected_etag=current.etag,
            request_id=None,
        )
        by_code = {m["module_code"]: m for m in updated.body["modules"]}
        assert by_code[APPOINTMENT_BOOKING]["is_enabled"] is True

    def test_session_dependency_outage_maps_to_workspace_unavailable(self):
        owner, token, _ = make_account()
        workspace = self._create_workspace(owner)

        def unavailable(_token):
            raise DependencyUnavailable

        service = PlanAccessService(unavailable, unavailable)
        with pytest.raises(Unavailable):
            service.read(token, workspace.pk)
        with pytest.raises(Unavailable):
            service.update_module_enabled(
                token,
                workspace.pk,
                module_code=APPOINTMENT_BOOKING,
                is_enabled=True,
                expected_etag='"v1"',
                request_id=None,
            )
