import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type OnboardingStatus = "in_progress" | "confirmed";

export const ONBOARDING_STEPS = [
  "profile",
  "locations",
  "services",
  "providers",
  "customers",
  "modules",
  "review",
] as const;

export type OnboardingStep = (typeof ONBOARDING_STEPS)[number];

export const ELIGIBLE_MODULES = [
  "professional_profile",
  "service_catalog",
] as const;

export type ModuleCode = (typeof ELIGIBLE_MODULES)[number];

export type OnboardingRecord = {
  id: string | null;
  workspace_id: string;
  status: OnboardingStatus;
  current_step: OnboardingStep;
  selected_modules: ModuleCode[];
  draft_payload: Record<string, unknown>;
  confirmed_at: string | null;
  version: number;
  created_at: string | null;
  updated_at: string | null;
};

export type OnboardingSnapshot = {
  onboarding: OnboardingRecord;
  etag: string;
};

export type OnboardingPatch = {
  current_step?: OnboardingStep;
  selected_modules?: ModuleCode[];
  draft_payload?: Record<string, unknown>;
  key?: string;
};

export type OnboardingFieldError = {
  field: string;
  message?: string;
};

export class OnboardingError extends Error {
  constructor(
    public code: string,
    public retryAfter = 0,
    public fields: string[] = [],
    public errors: OnboardingFieldError[] = [],
  ) {
    super(code);
  }
}

const base = "/v1/onboarding";

function validOnboarding(
  value: unknown,
  workspace: string,
): value is OnboardingRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    (row.id === null || typeof row.id === "string") &&
    (row.status === "in_progress" || row.status === "confirmed") &&
    typeof row.current_step === "string" &&
    (ONBOARDING_STEPS as readonly string[]).includes(row.current_step) &&
    Array.isArray(row.selected_modules) &&
    row.selected_modules.every((m) =>
      (ELIGIBLE_MODULES as readonly string[]).includes(String(m)),
    ) &&
    Boolean(row.draft_payload) &&
    typeof row.draft_payload === "object" &&
    !Array.isArray(row.draft_payload) &&
    (row.confirmed_at === null || typeof row.confirmed_at === "string") &&
    typeof row.version === "number" &&
    (row.created_at === null || typeof row.created_at === "string") &&
    (row.updated_at === null || typeof row.updated_at === "string")
  );
}

function parseErrors(data: unknown): OnboardingFieldError[] {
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
      throw new OnboardingError(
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
    if (error instanceof OnboardingError || signal.aborted) throw error;
    throw new OnboardingError("transport_error");
  }
}

export async function fetchOnboarding(
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
): Promise<OnboardingSnapshot> {
  const { data, etag } = await request(base, locale, workspace, signal);
  if (!validOnboarding(data, workspace)) {
    throw new OnboardingError("transport_error");
  }
  return {
    onboarding: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function saveOnboarding(
  locale: Locale,
  workspace: string,
  patch: OnboardingPatch,
  etag: string | null,
  version: number,
  signal: AbortSignal,
): Promise<OnboardingSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = patch;
  const { data, etag: nextEtag } = await request(
    base,
    locale,
    workspace,
    signal,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(version > 0 && etag ? { "If-Match": etag } : {}),
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validOnboarding(data, workspace)) {
    throw new OnboardingError("transport_error");
  }
  return {
    onboarding: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

export async function confirmOnboarding(
  locale: Locale,
  workspace: string,
  selectedModules: ModuleCode[],
  key: string,
  signal: AbortSignal,
): Promise<OnboardingSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { data, etag } = await request(
    `${base}/confirm`,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "Idempotency-Key": key,
      },
      body: JSON.stringify({ selected_modules: selectedModules }),
    },
  );
  if (!validOnboarding(data, workspace)) {
    throw new OnboardingError("transport_error");
  }
  return {
    onboarding: data,
    etag: etag ?? `"v${data.version}"`,
  };
}
