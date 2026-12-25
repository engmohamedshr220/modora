import type { Locale } from "../i18n/messages";

export type AuditAction =
  | "workspace.created"
  | "workspace.settings_updated"
  | "workspace.support_inspected";

export type InspectionScope =
  "workspace_settings" | "entitlements" | "audit_history" | "onboarding_status";

export type WorkspaceAuditEntry = {
  id: string;
  action: AuditAction | string;
  actor_membership_id: string;
  occurred_at: string;
  request_id: string | null;
  changed_fields: unknown;
};

export type WorkspaceAuditPage = {
  results: WorkspaceAuditEntry[];
  next_cursor: string | null;
  has_more: boolean;
  limit: number;
};

export type SupportInspectionResult = {
  audit_entry_id: string;
  workspace_id: string;
  scope: InspectionScope;
  inspected_at: string;
  summary: Record<string, unknown>;
};

export class SupportAccessError extends Error {
  constructor(
    public readonly code: string,
    public readonly status?: number,
  ) {
    super(code);
    this.name = "SupportAccessError";
  }
}

const uuidRe =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function isAuditEntry(value: unknown): value is WorkspaceAuditEntry {
  if (!value || typeof value !== "object") return false;
  const item = value as WorkspaceAuditEntry;
  return (
    typeof item.id === "string" &&
    uuidRe.test(item.id) &&
    typeof item.action === "string" &&
    typeof item.actor_membership_id === "string" &&
    uuidRe.test(item.actor_membership_id) &&
    typeof item.occurred_at === "string" &&
    (item.request_id === null || typeof item.request_id === "string")
  );
}

async function parseError(response: Response): Promise<SupportAccessError> {
  try {
    const body = (await response.json()) as { code?: unknown };
    if (typeof body?.code === "string") {
      return new SupportAccessError(body.code, response.status);
    }
  } catch {
    // Fallback to status-derived error code.
  }
  if (response.status === 401) {
    return new SupportAccessError("authentication_required", 401);
  }
  if (response.status === 403) {
    return new SupportAccessError("permission_denied", 403);
  }
  return new SupportAccessError("transport_error", response.status);
}

export async function listWorkspaceAuditEntries(
  locale: Locale,
  workspaceId: string,
  options: {
    action?: AuditAction | "";
    limit?: number;
    cursor?: string | null;
  } = {},
  signal?: AbortSignal,
): Promise<WorkspaceAuditPage> {
  const params = new URLSearchParams();
  if (options.action) params.set("action", options.action);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const path = query
    ? `/v1/workspace_audit_entries?${query}`
    : "/v1/workspace_audit_entries";

  const response = await fetch(path, {
    method: "GET",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Accept-Language": locale,
      "Modora-Workspace": workspaceId,
    },
    signal,
  });

  if (!response.ok) throw await parseError(response);
  const data = (await response.json()) as WorkspaceAuditPage | null;
  if (
    !data ||
    !Array.isArray(data.results) ||
    !data.results.every(isAuditEntry) ||
    (data.next_cursor !== null && typeof data.next_cursor !== "string") ||
    typeof data.has_more !== "boolean" ||
    typeof data.limit !== "number"
  ) {
    throw new SupportAccessError("transport_error", response.status);
  }
  return data;
}

export async function inspectWorkspaceSupport(
  locale: Locale,
  workspaceId: string,
  csrfToken: string,
  payload: { scope: InspectionScope; reason: string },
  signal?: AbortSignal,
): Promise<SupportInspectionResult> {
  const response = await fetch("/v1/workspace_support_access/inspect", {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      "Accept-Language": locale,
      "Modora-Workspace": workspaceId,
      "X-CSRFToken": csrfToken,
    },
    body: JSON.stringify(payload),
    signal,
  });

  if (!response.ok) throw await parseError(response);
  const data = (await response.json()) as SupportInspectionResult | null;
  if (
    !data ||
    typeof data.audit_entry_id !== "string" ||
    typeof data.workspace_id !== "string" ||
    typeof data.scope !== "string" ||
    typeof data.inspected_at !== "string" ||
    !data.summary ||
    typeof data.summary !== "object"
  ) {
    throw new SupportAccessError("transport_error", response.status);
  }
  return data;
}
