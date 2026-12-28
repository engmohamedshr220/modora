import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const CASE_STATUSES = [
  "open",
  "in_progress",
  "on_hold",
  "closed",
  "archived",
] as const;
export type CaseStatus = (typeof CASE_STATUSES)[number];

export const CASE_TRANSITION_ACTIONS = [
  "start",
  "hold",
  "close",
  "reopen",
  "archive",
] as const;
export type CaseTransitionAction = (typeof CASE_TRANSITION_ACTIONS)[number];

export const PARTY_ROLES = [
  "client",
  "opposing",
  "witness",
  "counsel",
  "other",
] as const;
export type PartyRole = (typeof PARTY_ROLES)[number];

export type LegalCase = {
  id: string;
  case_number: string;
  title: string;
  case_type: string;
  status: CaseStatus;
  summary: string;
  branch_id: string | null;
  department_id: string | null;
  lead_account_id: string | null;
  opened_at: string;
  closed_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type CasePage = {
  items: LegalCase[];
  next_cursor: string | null;
};

export type CaseCreatePayload = {
  title: string;
  case_type: string;
  summary?: string;
  branch_id?: string | null;
  department_id?: string | null;
  lead_account_id?: string | null;
};

export type CaseUpdatePayload = Partial<CaseCreatePayload>;

export type CaseParty = {
  id: string;
  case_id: string;
  party_role: PartyRole;
  display_name: string;
  customer_id: string | null;
  contact_email: string;
  contact_phone: string;
  created_at: string;
  updated_at: string;
};

export type CasePartyCreatePayload = {
  party_role: PartyRole;
  display_name: string;
  customer_id?: string | null;
  contact_email?: string;
  contact_phone?: string;
};

export type CasePartyUpdatePayload = Partial<CasePartyCreatePayload>;

const legalErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "precondition_required",
  "precondition_failed",
  "stale_version",
  "invalid_state_transition",
  "idempotency_key_required",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "rate_limited",
  "service_unavailable",
] as const;

export type LegalErrorCode =
  (typeof legalErrorCodes)[number] | "transport_error";

export class LegalApiError extends Error {
  constructor(
    public code: LegalErrorCode,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): LegalErrorCode {
  return (
    legalErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

async function legalRequest<T>(
  path: string,
  locale: Locale,
  workspaceId: string,
  options: RequestInit = {},
): Promise<{ data: T; etag: string | null; replayed: boolean }> {
  try {
    const response = await fetch(path, {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        Accept: "application/json",
        "Accept-Language": locale,
        "Modora-Workspace": workspaceId,
        ...(options.headers as Record<string, string> | undefined),
      },
    });
    const text = await response.text();
    let data: unknown = null;
    if (text) {
      try {
        data = JSON.parse(text) as unknown;
      } catch {
        data = null;
      }
    }
    if (!response.ok) {
      const problem = (data ?? {}) as { code?: unknown };
      throw new LegalApiError(
        parseErrorCode(problem.code),
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return {
      data: data as T,
      etag: response.headers.get("ETag"),
      replayed: response.headers.get("Idempotent-Replayed") === "true",
    };
  } catch (error) {
    if (
      error instanceof LegalApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new LegalApiError("transport_error");
  }
}

function normalizeCasePage(data: unknown): CasePage {
  const payload = (data ?? {}) as {
    items?: unknown;
    next_cursor?: unknown;
  };
  return {
    items: Array.isArray(payload.items) ? (payload.items as LegalCase[]) : [],
    next_cursor:
      typeof payload.next_cursor === "string" ? payload.next_cursor : null,
  };
}

export async function listCases(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: CaseStatus;
    caseType?: string;
    leadAccountId?: string;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<CasePage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.caseType) params.set("case_type", options.caseType);
  if (options.leadAccountId)
    params.set("lead_account_id", options.leadAccountId);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await legalRequest<unknown>(
    `/v1/cases${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizeCasePage(data);
}

export async function getCase(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  signal?: AbortSignal,
): Promise<{ item: LegalCase; etag: string }> {
  const { data, etag } = await legalRequest<LegalCase>(
    `/v1/cases/${encodeURIComponent(caseId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    item: data,
    etag: etag ?? `"${data.version}"`,
  };
}

export async function createCase(
  locale: Locale,
  workspaceId: string,
  payload: CaseCreatePayload,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<{ item: LegalCase; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, etag, replayed } = await legalRequest<LegalCase>(
    "/v1/cases",
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return {
    item: data,
    etag: etag ?? `"${data.version}"`,
    replayed,
  };
}

export async function updateCase(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  payload: CaseUpdatePayload,
  etag: string,
  signal?: AbortSignal,
): Promise<{ item: LegalCase; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag: nextEtag } = await legalRequest<LegalCase>(
    `/v1/cases/${encodeURIComponent(caseId)}`,
    locale,
    workspaceId,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return {
    item: data,
    etag: nextEtag ?? `"${data.version}"`,
  };
}

/**
 * Execute a case lifecycle transition.
 * Sends an empty POST with NO Content-Type header or request body per contract.
 */
export async function transitionCase(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  action: CaseTransitionAction,
  etag: string,
  options: { idempotencyKey?: string; signal?: AbortSignal } = {},
): Promise<{ item: LegalCase; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const {
    data,
    etag: nextEtag,
    replayed,
  } = await legalRequest<LegalCase>(
    `/v1/cases/${encodeURIComponent(caseId)}/${action}`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(options.idempotencyKey
          ? { "Idempotency-Key": options.idempotencyKey }
          : {}),
      },
      signal: options.signal,
    },
  );
  return {
    item: data,
    etag: nextEtag ?? `"${data.version}"`,
    replayed,
  };
}

export async function listCaseParties(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  signal?: AbortSignal,
): Promise<CaseParty[]> {
  const { data } = await legalRequest<{ items?: unknown }>(
    `/v1/cases/${encodeURIComponent(caseId)}/parties`,
    locale,
    workspaceId,
    { signal },
  );
  return Array.isArray(data?.items) ? (data.items as CaseParty[]) : [];
}

export async function createCaseParty(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  payload: CasePartyCreatePayload,
  options: { idempotencyKey?: string; signal?: AbortSignal } = {},
): Promise<{ party: CaseParty; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, replayed } = await legalRequest<CaseParty>(
    `/v1/cases/${encodeURIComponent(caseId)}/parties`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(options.idempotencyKey
          ? { "Idempotency-Key": options.idempotencyKey }
          : {}),
      },
      body: JSON.stringify(payload),
      signal: options.signal,
    },
  );
  return { party: data, replayed };
}

export async function updateCaseParty(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  partyId: string,
  payload: CasePartyUpdatePayload,
  signal?: AbortSignal,
): Promise<CaseParty> {
  const csrf = await csrfToken(locale);
  const { data } = await legalRequest<CaseParty>(
    `/v1/cases/${encodeURIComponent(caseId)}/parties/${encodeURIComponent(partyId)}`,
    locale,
    workspaceId,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return data;
}

export async function deleteCaseParty(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  partyId: string,
  signal?: AbortSignal,
): Promise<void> {
  const csrf = await csrfToken(locale);
  await legalRequest<null>(
    `/v1/cases/${encodeURIComponent(caseId)}/parties/${encodeURIComponent(partyId)}`,
    locale,
    workspaceId,
    {
      method: "DELETE",
      headers: {
        "X-CSRFToken": csrf,
      },
      signal,
    },
  );
}
