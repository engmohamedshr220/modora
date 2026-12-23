import type { Locale } from "../i18n/messages";

const codes = [
  "validation_error",
  "invalid_recovery_code",
  "password_confirmation_mismatch",
  "invalid_recovery_password",
  "permission_denied",
  "rate_limited",
  "service_unavailable",
  "internal_error",
  "payload_too_large",
  "unsupported_media_type",
  "method_not_allowed",
] as const;
type RecoveryCode = (typeof codes)[number] | "transport_error";

export class RecoveryError extends Error {
  constructor(
    public code: RecoveryCode,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

async function mutate(
  operation: "request" | "resend" | "complete",
  locale: Locale,
  data: object,
  signal?: AbortSignal,
) {
  try {
    const proof = await fetch("/v1/identity/sessions/csrf", {
      credentials: "same-origin",
      cache: "no-store",
      signal,
      headers: { "Accept-Language": locale },
    });
    const token = (await proof.json())?.csrf_token;
    if (!proof.ok || typeof token !== "string" || !token)
      throw new RecoveryError("transport_error");
    const response = await fetch("/v1/identity/recovery/" + operation, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      signal,
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": token,
        "Accept-Language": locale,
      },
      body: JSON.stringify(data),
    });
    const body = await response.json().catch(() => null);
    if (!response.ok) {
      const code = codes.find((candidate) => candidate === body?.code);
      const retry = Number(response.headers.get("Retry-After"));
      throw new RecoveryError(
        code ?? "transport_error",
        Number.isSafeInteger(retry) && retry > 0 ? retry : 0,
      );
    }
    if (
      body?.status !==
      (operation === "complete" ? "password_reset" : "accepted")
    )
      throw new RecoveryError("transport_error");
  } catch (error) {
    if (
      error instanceof RecoveryError ||
      (error instanceof DOMException && error.name === "AbortError")
    )
      throw error;
    throw new RecoveryError("transport_error");
  }
}

export function requestRecovery(
  locale: Locale,
  email: string,
  resend = false,
  signal?: AbortSignal,
) {
  return mutate(resend ? "resend" : "request", locale, { email }, signal);
}

export function completeRecovery(
  locale: Locale,
  email: string,
  code: string,
  password: string,
  password_confirmation: string,
  signal?: AbortSignal,
) {
  return mutate(
    "complete",
    locale,
    { email, code, password, password_confirmation },
    signal,
  );
}
