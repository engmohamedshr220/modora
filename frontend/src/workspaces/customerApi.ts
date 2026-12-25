import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type CustomerIdentityMode = "reuse_existing" | "allow_distinct";
export type MatchField = "email" | "phone";

export type CustomerIdentityPolicy = {
  id: string | null;
  workspace_id: string;
  mode: CustomerIdentityMode;
  match_fields: MatchField[];
  allow_guest_booking: boolean;
  version: number;
  created_at: string | null;
  updated_at: string | null;
};

export type CustomerPolicySnapshot = {
  policy: CustomerIdentityPolicy;
  etag: string;
};

export type CustomerPolicyPatch = {
  mode?: CustomerIdentityMode;
  match_fields?: MatchField[];
  allow_guest_booking?: boolean;
};

export type CustomerRecord = {
  id: string;
  workspace_id: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  preferred_locale: Locale | null;
  notes: string;
  is_active: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

export type CustomerSnapshot = {
  customer: CustomerRecord;
  etag: string;
};

export type CustomerPage = {
  results: CustomerRecord[];
  next: string | null;
  previous: string | null;
};

export type CustomerInput = {
  full_name: string;
  email?: string | null;
  phone?: string | null;
  preferred_locale?: Locale | null;
  notes?: string;
  is_active?: boolean;
  key?: string;
};

export type CustomerPatch = {
  full_name?: string;
  email?: string | null;
  phone?: string | null;
  preferred_locale?: Locale | null;
  notes?: string;
  is_active?: boolean;
  key?: string;
};

export type CustomerFieldError = {
  field: string;
  message?: string;
};

export class CustomerError extends Error {
  constructor(
    public code: string,
    public retryAfter = 0,
    public fields: string[] = [],
    public errors: CustomerFieldError[] = [],
  ) {
    super(code);
  }
}

const policyBase = "/v1/customer_identity_policy";
const customersBase = "/v1/customers";

function validPolicy(
  value: unknown,
  workspace: string,
): value is CustomerIdentityPolicy {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    (row.id === null || typeof row.id === "string") &&
    (row.mode === "reuse_existing" || row.mode === "allow_distinct") &&
    Array.isArray(row.match_fields) &&
    row.match_fields.every((f) => f === "email" || f === "phone") &&
    typeof row.allow_guest_booking === "boolean" &&
    typeof row.version === "number" &&
    (row.created_at === null || typeof row.created_at === "string") &&
    (row.updated_at === null || typeof row.updated_at === "string")
  );
}

function validCustomer(
  value: unknown,
  workspace: string,
): value is CustomerRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    ["id", "full_name", "notes", "created_at", "updated_at"].every(
      (key) => typeof row[key] === "string",
    ) &&
    (row.email === null || typeof row.email === "string") &&
    (row.phone === null || typeof row.phone === "string") &&
    (row.preferred_locale === null ||
      row.preferred_locale === "ar" ||
      row.preferred_locale === "en") &&
    typeof row.is_active === "boolean" &&
    typeof row.version === "number"
  );
}

function parseErrors(data: unknown): CustomerFieldError[] {
  const raw = (data as { errors?: unknown })?.errors;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter(
      (item): item is { field: string; message?: string } =>
        Boolean(item) &&
        typeof item === "object" &&
        typeof (item as { field?: unknown }).field === "string",
    )
    .map((item) => ({
      field: item.field,
      ...(typeof item.message === "string" ? { message: item.message } : {}),
    }));
}

async function request(
  url: string,
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  options: RequestInit = {},
) {
  try {
    const response = await fetch(url, {
      ...options,
      signal,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Accept-Language": locale,
        "Modora-Workspace": workspace,
        ...options.headers,
      },
    });
    const data: unknown = await response.json();
    if (!response.ok) {
      const code = (data as { code?: string })?.code ?? "transport_error";
      const errors = parseErrors(data);
      throw new CustomerError(
        code,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
        errors.map((item) => item.field),
        errors,
      );
    }
    return {
      data,
      etag: response.headers.get("ETag"),
    };
  } catch (error) {
    if (error instanceof CustomerError || signal.aborted) throw error;
    throw new CustomerError("transport_error");
  }
}

export async function fetchCustomerPolicy(
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
): Promise<CustomerPolicySnapshot> {
  const { data, etag } = await request(policyBase, locale, workspace, signal);
  if (!validPolicy(data, workspace)) {
    throw new CustomerError("transport_error");
  }
  return {
    policy: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function saveCustomerPolicy(
  locale: Locale,
  workspace: string,
  patch: CustomerPolicyPatch,
  etag: string | null,
  version: number,
  signal: AbortSignal,
): Promise<CustomerPolicySnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { data, etag: nextEtag } = await request(
    policyBase,
    locale,
    workspace,
    signal,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(version > 0 && etag ? { "If-Match": etag } : {}),
      },
      body: JSON.stringify(patch),
    },
  );
  if (!validPolicy(data, workspace)) {
    throw new CustomerError("transport_error");
  }
  return {
    policy: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

function cursorFromLink(link: string | null): string | null {
  if (!link) return null;
  const url = new URL(link, window.location.origin);
  if (url.origin !== window.location.origin || url.pathname !== customersBase) {
    throw new CustomerError("transport_error");
  }
  const cursor = url.searchParams.get("cursor");
  if (!cursor) throw new CustomerError("transport_error");
  return cursor;
}

export async function listCustomers(
  locale: Locale,
  workspace: string,
  options: {
    cursor?: string | null;
    q?: string;
    isActive?: boolean | null;
  },
  signal: AbortSignal,
): Promise<CustomerPage> {
  const params = new URLSearchParams({ limit: "25" });
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.q?.trim()) params.set("q", options.q.trim());
  if (options.isActive !== undefined && options.isActive !== null) {
    params.set("is_active", String(options.isActive));
  }
  const { data } = await request(
    `${customersBase}?${params}`,
    locale,
    workspace,
    signal,
  );
  const page = data as CustomerPage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) => validCustomer(row, workspace))
  ) {
    throw new CustomerError("transport_error");
  }
  return {
    results: page.results,
    next: cursorFromLink(page.next),
    previous: cursorFromLink(page.previous),
  };
}

export async function getCustomer(
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
): Promise<CustomerSnapshot> {
  const { data, etag } = await request(
    `${customersBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
  );
  if (!validCustomer(data, workspace) || data.id !== id) {
    throw new CustomerError("transport_error");
  }
  return {
    customer: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function createCustomer(
  locale: Locale,
  workspace: string,
  input: CustomerInput,
  signal: AbortSignal,
): Promise<CustomerSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = input;
  const { data, etag } = await request(
    customersBase,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validCustomer(data, workspace)) {
    throw new CustomerError("transport_error");
  }
  return {
    customer: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function updateCustomer(
  locale: Locale,
  workspace: string,
  id: string,
  patch: CustomerPatch,
  etag: string,
  signal: AbortSignal,
): Promise<CustomerSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = patch;
  const { data, etag: nextEtag } = await request(
    `${customersBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validCustomer(data, workspace) || data.id !== id) {
    throw new CustomerError("transport_error");
  }
  return {
    customer: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}
