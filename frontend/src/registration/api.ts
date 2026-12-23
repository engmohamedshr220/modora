import type { Locale } from "../i18n/messages";

type Operation = "request" | "resend" | "complete";
type ProblemCode =
  | "validation_error"
  | "invalid_verification"
  | "permission_denied"
  | "method_not_allowed"
  | "payload_too_large"
  | "unsupported_media_type"
  | "rate_limited"
  | "service_unavailable"
  | "internal_error"
  | "transport_error";

export class RegistrationError extends Error {
  constructor(
    public code: ProblemCode,
    public retryAfter = 0,
    public field?: string,
  ) {
    super(code);
  }
}

export async function register(
  operation: Operation,
  locale: Locale,
  data: { email: string; code?: string; password?: string },
): Promise<void> {
  try {
    const response = await fetch(`/v1/identity/registrations/${operation}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept-Language": locale,
      },
      credentials: "omit",
      cache: "no-store",
      body: JSON.stringify(data),
    });
    if (response.ok) return;
    const body = await response.json().catch(() => null);
    const codes: ProblemCode[] = [
      "validation_error",
      "invalid_verification",
      "permission_denied",
      "method_not_allowed",
      "payload_too_large",
      "unsupported_media_type",
      "rate_limited",
      "service_unavailable",
      "internal_error",
    ];
    const code = codes.includes(body?.code) ? body.code : "transport_error";
    const retry = Number(response.headers.get("Retry-After"));
    throw new RegistrationError(
      code,
      Number.isFinite(retry) && retry > 0 ? retry : 0,
      body?.errors?.[0]?.field,
    );
  } catch (error) {
    if (error instanceof RegistrationError) throw error;
    throw new RegistrationError("transport_error");
  }
}
