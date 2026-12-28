export type WorkspaceAppKey =
  | "all"
  | "overview"
  | "appointments"
  | "teams"
  | "resources"
  | "capacity"
  | "crm"
  | "payments"
  | "orders"
  | "legal"
  | "settings";

export const OFFERING_TO_APP_KEY: Record<string, WorkspaceAppKey> = {
  solo_appointments: "appointments",
  team_scheduling: "teams",
  resources: "resources",
  capacity: "capacity",
  crm: "crm",
  payments: "payments",
  orders: "orders",
  legal: "legal",
};

const VALID_APP_KEYS = new Set<WorkspaceAppKey>([
  "all",
  "overview",
  "appointments",
  "teams",
  "resources",
  "capacity",
  "crm",
  "payments",
  "orders",
  "legal",
  "settings",
]);

export function readInitialAppKey(): WorkspaceAppKey {
  const param = new URLSearchParams(window.location.search).get("app");
  if (param && VALID_APP_KEYS.has(param as WorkspaceAppKey)) {
    return param as WorkspaceAppKey;
  }
  return "all";
}

export function syncAppKeyToUrl(appKey: WorkspaceAppKey): void {
  const url = new URL(window.location.href);
  if (appKey === "all") {
    url.searchParams.delete("app");
  } else {
    url.searchParams.set("app", appKey);
  }
  window.history.replaceState(null, "", url.pathname + url.search + url.hash);
}
