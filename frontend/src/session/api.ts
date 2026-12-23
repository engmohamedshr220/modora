import type { Locale } from "../i18n/messages";

export type CurrentSession = {
  account: { email: string };
  idle_expires_at: string;
  absolute_expires_at: string;
  server_time: string;
};

const base = "/v1/identity/sessions";
const codes = [
  "validation_error",
  "invalid_credentials",
  "authentication_required",
  "permission_denied",
  "session_already_active",
  "rate_limited",
  "service_unavailable",
  "payload_too_large",
  "unsupported_media_type",
  "method_not_allowed",
  "internal_error",
] as const;
type SessionCode = (typeof codes)[number] | "transport_error";

export class SessionError extends Error {
  constructor(public code: SessionCode) {
    super(code);
  }
}

async function request(
  path: string,
  locale: Locale,
  options: RequestInit = {},
) {
  try {
    const response = await fetch(base + path, {
      ...options,
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Accept-Language": locale, ...options.headers },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const code = codes.find((candidate) => candidate === body?.code);
      throw new SessionError(code ?? "transport_error");
    }
    return response;
  } catch (error) {
    if (
      error instanceof SessionError ||
      (error instanceof DOMException && error.name === "AbortError")
    )
      throw error;
    throw new SessionError("transport_error");
  }
}

export async function currentSession(
  locale: Locale,
  signal?: AbortSignal,
): Promise<CurrentSession | null> {
  try {
    const response = await request("/current", locale, { signal });
    const data = await response.json();
    if (
      typeof data?.account?.email !== "string" ||
      ![data.idle_expires_at, data.absolute_expires_at, data.server_time].every(
        (value) =>
          typeof value === "string" && Number.isFinite(Date.parse(value)),
      )
    )
      throw new SessionError("transport_error");
    return data as CurrentSession;
  } catch (error) {
    if (
      error instanceof SessionError &&
      error.code === "authentication_required"
    )
      return null;
    throw error;
  }
}

export async function csrfToken(locale: Locale): Promise<string> {
  const proof = await request("/csrf", locale);
  const { csrf_token: token } = await proof.json();
  if (typeof token !== "string" || !token)
    throw new SessionError("transport_error");
  return token;
}

async function mutate(path: string, locale: Locale, data: object) {
  const token = await csrfToken(locale);
  return request(path, locale, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRFToken": token },
    body: JSON.stringify(data),
  });
}

export async function signIn(
  locale: Locale,
  email: string,
  password: string,
): Promise<void> {
  await mutate("", locale, { email, password });
}

export async function recordActivity(locale: Locale): Promise<CurrentSession> {
  const response = await mutate("/current/activity", locale, {});
  const data = await response.json();
  if (
    typeof data?.account?.email !== "string" ||
    ![data.idle_expires_at, data.absolute_expires_at, data.server_time].every(
      (value) =>
        typeof value === "string" && Number.isFinite(Date.parse(value)),
    )
  )
    throw new SessionError("transport_error");
  return data as CurrentSession;
}

export async function revokeSession(
  locale: Locale,
  all: boolean,
): Promise<void> {
  await mutate(all ? "/revoke-all" : "/current/revoke", locale, {});
}
