import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const credentialScopes = [
  "workspace_settings:read",
  "workspace_settings:write",
  "catalog:read",
  "catalog:write",
  "customers:read",
  "customers:write",
  "booking_policy:read",
  "booking_policy:write",
  "appointments:read",
  "appointments:write",
  "capacity:read",
  "capacity:write",
  "crm:read",
  "crm:write",
  "deals:read",
  "deals:write",
  "pipeline:write",
  "workspace_metrics:read",
  "follow_ups:read",
  "follow_ups:write",
  "follow_ups:complete",
  "billing:read",
  "billing:write",
  "payments:read",
  "payments:write",
  "payments:refund",
  "menu:read",
  "menu:write",
  "orders:read",
  "orders:write",
  "legal_cases:read",
  "legal_cases:write",
  "legal_documents:read",
  "legal_documents:write",
  "legal_tasks:read",
  "legal_tasks:write",
] as const;

export type Scope = (typeof credentialScopes)[number];
export type Credential = {
  id: string;
  workspace_id: string;
  label: string;
  scopes: Scope[];
  status: "active" | "expired" | "revoked";
  created_at: string;
  updated_at: string;
  expires_at: string;
  revoked_at: string | null;
};
export type CredentialPage = {
  results: Credential[];
  next: string | null;
  previous: string | null;
};
export type CredentialCommand = {
  action: "issue" | "rotate" | "revoke";
  id?: string;
  label?: string;
  scopes?: Scope[];
  key?: string;
};

export class CredentialError extends Error {
  constructor(
    public code: string,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

const base = "/v1/api_credentials";

async function request(
  locale: Locale,
  workspace: string,
  path: string,
  signal: AbortSignal,
  options: RequestInit = {},
) {
  try {
    const response = await fetch(base + path, {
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
      throw new CredentialError(
        code,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return {
      data,
      replayed: response.headers.get("Idempotent-Replayed") === "true",
    };
  } catch (error) {
    if (error instanceof CredentialError || signal.aborted) throw error;
    throw new CredentialError("transport_error");
  }
}

function validCredential(
  value: unknown,
  workspace: string,
): value is Credential {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    ["id", "label", "created_at", "updated_at", "expires_at"].every(
      (key) => typeof row[key] === "string",
    ) &&
    ["active", "expired", "revoked"].includes(String(row.status)) &&
    Array.isArray(row.scopes) &&
    row.scopes.every((scope) => credentialScopes.includes(scope))
  );
}

function cursorFromLink(link: string | null) {
  if (!link) return null;
  const url = new URL(link, window.location.origin);
  if (url.origin !== window.location.origin || url.pathname !== base)
    throw new CredentialError("transport_error");
  const cursor = url.searchParams.get("cursor");
  if (!cursor) throw new CredentialError("transport_error");
  return cursor;
}

export async function listCredentials(
  locale: Locale,
  workspace: string,
  cursor: string | null,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({ limit: "25" });
  if (cursor) params.set("cursor", cursor);
  const { data } = await request(locale, workspace, "?" + params, signal);
  const page = data as CredentialPage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) => validCredential(row, workspace))
  )
    throw new CredentialError("transport_error");
  return {
    results: page.results,
    next: cursorFromLink(page.next),
    previous: cursorFromLink(page.previous),
  };
}

export async function manageCredential(
  locale: Locale,
  workspace: string,
  command: CredentialCommand,
  signal: AbortSignal,
) {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const path =
    command.action === "issue" ? "" : "/" + command.id + "/" + command.action;
  const { data, replayed } = await request(locale, workspace, path, signal, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrf,
      ...(command.key ? { "Idempotency-Key": command.key } : {}),
    },
    body: JSON.stringify(
      command.action === "issue"
        ? { label: command.label, scopes: command.scopes }
        : {},
    ),
  });
  if (!validCredential(data, workspace))
    throw new CredentialError("transport_error");
  const secret = (data as Credential & { secret?: unknown }).secret;
  if (
    secret != null &&
    (typeof secret !== "string" || !/^mdc_[A-Za-z0-9_-]{43}$/.test(secret))
  )
    throw new CredentialError("transport_error");
  if (
    (command.action !== "revoke" && (replayed ? secret != null : !secret)) ||
    (command.action === "revoke" && secret != null)
  )
    throw new CredentialError("transport_error");
  return {
    metadata: data,
    secret: typeof secret === "string" ? secret : null,
    replayed,
  };
}
