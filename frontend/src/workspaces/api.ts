import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type Workspace = {
  id: string;
  name: string;
  default_locale: Locale;
  currency: string;
  time_zone: string;
  created_at: string;
  updated_at: string;
};

const codes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "method_not_allowed",
  "idempotency_in_progress",
  "idempotency_key_reused",
  "workspace_already_owned",
  "payload_too_large",
  "unsupported_media_type",
  "rate_limited",
  "internal_error",
  "service_unavailable",
] as const;
const settingsCodes = [
  "not_found",
  "precondition_failed",
  "precondition_required",
] as const;
type Code =
  (typeof codes)[number] | (typeof settingsCodes)[number] | "transport_error";

export class WorkspaceError extends Error {
  constructor(
    public code: Code,
    public retryAfter = 0,
    public field?: string,
    public fields: string[] = [],
  ) {
    super(code);
  }
}

function validWorkspace(value: unknown): value is Workspace {
  if (!value || typeof value !== "object") return false;
  const data = value as Record<string, unknown>;
  return (
    ["id", "name", "currency", "time_zone", "created_at", "updated_at"].every(
      (field) => typeof data[field] === "string",
    ) &&
    (data.default_locale === "ar" || data.default_locale === "en")
  );
}

async function request(
  path: string,
  locale: Locale,
  options: RequestInit = {},
) {
  try {
    const response = await fetch("/v1/workspaces" + path, {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Accept-Language": locale, ...options.headers },
    });
    const data = await response.json();
    if (!response.ok) {
      const code =
        codes.find((candidate) => candidate === data?.code) ??
        settingsCodes.find((candidate) => candidate === data?.code) ??
        "transport_error";
      throw new WorkspaceError(
        code,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
        data?.errors?.[0]?.field,
      );
    }
    return data as unknown;
  } catch (error) {
    if (
      error instanceof WorkspaceError ||
      (error instanceof DOMException && error.name === "AbortError")
    )
      throw error;
    throw new WorkspaceError("transport_error");
  }
}

export async function ownedWorkspace(
  locale: Locale,
  signal?: AbortSignal,
): Promise<Workspace | null> {
  const data = (await request("/owned", locale, { signal })) as {
    workspace?: unknown;
  };
  if (data?.workspace === null) return null;
  if (!validWorkspace(data?.workspace))
    throw new WorkspaceError("transport_error");
  return data.workspace;
}

export type CreateCommand = {
  name: string;
  default_locale: Locale;
  key: string;
};

export async function createWorkspace(
  locale: Locale,
  command: CreateCommand,
): Promise<Workspace> {
  const token = await csrfToken(locale);
  const data = await request("", locale, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": token,
      "Idempotency-Key": command.key,
    },
    body: JSON.stringify({
      name: command.name,
      default_locale: command.default_locale,
    }),
  });
  if (!validWorkspace(data)) throw new WorkspaceError("transport_error");
  return data;
}

export type SettingsSnapshot = { workspace: Workspace; etag: string };

export async function currentWorkspace(
  locale: Locale,
  id: string,
  signal?: AbortSignal,
): Promise<SettingsSnapshot> {
  return settingsRequest(locale, id, { signal });
}

async function settingsRequest(
  locale: Locale,
  id: string,
  options: RequestInit,
): Promise<SettingsSnapshot> {
  try {
    const response = await fetch("/v1/workspaces/current", {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Accept-Language": locale,
        "Modora-Workspace": id,
        ...options.headers,
      },
    });
    const data: unknown = await response.json();
    if (!response.ok) {
      const problem = data as { code?: string; errors?: { field: string }[] };
      const code =
        codes.find((candidate) => candidate === problem?.code) ??
        settingsCodes.find((candidate) => candidate === problem?.code) ??
        "transport_error";
      throw new WorkspaceError(
        code,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
        problem?.errors?.[0]?.field,
        problem?.errors?.map((error) => error.field) ?? [],
      );
    }
    const etag = response.headers.get("ETag");
    if (!validWorkspace(data) || data.id !== id || !etag)
      throw new WorkspaceError("transport_error");
    return { workspace: data, etag };
  } catch (error) {
    if (
      error instanceof WorkspaceError ||
      (error instanceof DOMException && error.name === "AbortError")
    )
      throw error;
    throw new WorkspaceError("transport_error");
  }
}

export type SettingsPatch = Partial<
  Record<"default_locale" | "currency" | "time_zone", string>
>;

export async function updateWorkspace(
  locale: Locale,
  snapshot: SettingsSnapshot,
  patch: SettingsPatch,
  signal: AbortSignal,
): Promise<SettingsSnapshot> {
  const token = await csrfToken(locale);
  return settingsRequest(locale, snapshot.workspace.id, {
    method: "PATCH",
    signal,
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": token,
      "If-Match": snapshot.etag,
    },
    body: JSON.stringify(patch),
  });
}
