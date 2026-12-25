import type { Locale } from "../i18n/messages";

export type AvailabilityStatus = "available" | "coming_soon";

export interface PublicOffering {
  slug: string;
  status: AvailabilityStatus;
  waitlist_enabled: boolean;
  name_en: string;
  name_ar: string;
  description_en: string;
  description_ar: string;
  phase: string;
}

export interface WaitlistSubmission {
  email: string;
  locale: Locale;
  offering_slug: string;
  consent: boolean;
}

export interface WaitlistResponse {
  status: string;
  offering_slug: string;
  locale: Locale;
  already_registered: boolean;
}

export interface ProblemDetails {
  code?: string;
  title?: string;
  detail?: string;
  status?: number;
}

export class WaitlistApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.name = "WaitlistApiError";
    this.code = code;
    this.status = status;
  }
}

export async function fetchPublicOfferings(
  signal?: AbortSignal,
): Promise<PublicOffering[]> {
  const response = await fetch("/v1/public/offerings", {
    method: "GET",
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    throw new WaitlistApiError(
      "Unable to load offerings.",
      "offerings_fetch_failed",
      response.status,
    );
  }
  const data = (await response.json()) as { offerings?: PublicOffering[] };
  return Array.isArray(data.offerings) ? data.offerings : [];
}

export async function submitWaitlist(
  payload: WaitlistSubmission,
): Promise<WaitlistResponse> {
  const response = await fetch("/v1/public/waitlist", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, application/problem+json",
    },
    body: JSON.stringify(payload),
  });
  const body = (await response.json().catch(() => ({}))) as WaitlistResponse &
    ProblemDetails;

  if (!response.ok) {
    throw new WaitlistApiError(
      body.detail || "Unable to join the waitlist.",
      body.code || "waitlist_error",
      response.status,
    );
  }
  return body;
}
