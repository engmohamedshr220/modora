export type PlanUsageStatus =
  "ok" | "near_limit" | "at_limit" | "over_limit" | "unlimited" | "disabled";

export interface PlanModuleAccess {
  module_code:
    | "professional_profile"
    | "service_catalog"
    | "appointment_booking"
    | "resource_management"
    | "capacity_booking"
    | "crm";
  label: { en: string; ar: string };
  is_enabled: boolean;
  unit_limit: number | null;
  current_usage: number | null;
  remaining_units: number | null;
  usage_status: PlanUsageStatus;
  limit_reached: boolean;
  upgrade_needed: boolean;
}

export interface WorkspacePlanAccessSnapshot {
  workspace_id: string;
  plan_tier: string;
  commercial_status: string;
  commercial_notice: { en: string; ar: string };
  version: string;
  limit_reached: boolean;
  upgrade_needed: boolean;
  modules: PlanModuleAccess[];
}

export async function fetchWorkspacePlanAccess(
  workspaceId: string,
): Promise<{ data: WorkspacePlanAccessSnapshot; etag: string | null }> {
  const response = await fetch("/v1/workspace_plan_access", {
    method: "GET",
    credentials: "include",
    headers: {
      "Modora-Workspace": workspaceId,
      Accept: "application/json",
    },
  });
  if (!response.ok) {
    throw new Error(`Failed to load plan access (${response.status})`);
  }
  const data =
    (await response.json()) as Partial<WorkspacePlanAccessSnapshot> | null;
  if (
    !data ||
    typeof data.workspace_id !== "string" ||
    typeof data.plan_tier !== "string" ||
    !Array.isArray(data.modules)
  ) {
    throw new Error("Invalid plan access response");
  }
  return {
    data: data as WorkspacePlanAccessSnapshot,
    etag: response.headers.get("ETag"),
  };
}
