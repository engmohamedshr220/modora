import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type Stage = {
  code: string;
  label_en: string;
  label_ar: string;
  kind: "open" | "won" | "lost";
  state: "active" | "archived";
  position: number | null;
};
export type Pipeline = { version: number; stages: Stage[] };
export type Deal = {
  id: string;
  workspace_id: string;
  lead_id: string;
  branch_id: string | null;
  department_id: string | null;
  assignee_membership_id: string | null;
  title: string;
  stage_code: string;
  version: number;
  created_at: string;
  updated_at: string;
};
export type Activity = {
  id: string;
  kind:
    | "created"
    | "stage_changed"
    | "follow_up_created"
    | "follow_up_updated"
    | "follow_up_completed"
    | "follow_up_cancelled";
  from_stage_code: string | null;
  to_stage_code: string;
  actor_type: string;
  actor_id: string;
  request_id: string;
  occurred_at: string;
  follow_up_id?: string | null;
};
export type Page<T> = {
  results: T[];
  next: string | null;
  previous: string | null;
};
export class DealError extends Error {
  constructor(
    public code: string,
    public status: number,
    public stageCode?: string,
  ) {
    super(code);
  }
}
async function request<T>(
  locale: Locale,
  workspace: string,
  path: string,
  signal: AbortSignal,
  method = "GET",
  body?: unknown,
  etag?: string,
  key?: string,
): Promise<{ data: T; etag: string | null }> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    "Accept-Language": locale,
    "Modora-Workspace": workspace,
  };
  if (method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-CSRFToken"] = await csrfToken(locale);
    if (etag) headers["If-Match"] = etag;
    if (key) headers["Idempotency-Key"] = key;
  }
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      signal,
      credentials: "same-origin",
      cache: "no-store",
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new DealError("transport_error", 0);
  }
  const json: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const problem = json as { code?: string; stage_code?: string } | null;
    throw new DealError(
      problem?.code ?? "transport_error",
      response.status,
      problem?.stage_code,
    );
  }
  if (!json) throw new DealError("transport_error", response.status);
  return { data: json as T, etag: response.headers.get("ETag") };
}
const idPath = (id: string) => encodeURIComponent(id);
const query = (stage?: string, cursor?: string | null) => {
  const p = new URLSearchParams();
  if (stage) p.set("stage", stage);
  if (cursor) p.set("cursor", cursor);
  return p.size ? `?${p}` : "";
};
export const getPipeline = (l: Locale, w: string, s: AbortSignal) =>
  request<Pipeline>(l, w, "/v1/pipeline", s);
export const putPipeline = (
  l: Locale,
  w: string,
  stages: Pick<
    Stage,
    "code" | "label_en" | "label_ar" | "state" | "position"
  >[],
  etag: string,
  key: string,
  s: AbortSignal,
) =>
  request<{ version: number }>(
    l,
    w,
    "/v1/pipeline",
    s,
    "PUT",
    { stages },
    etag,
    key,
  );
export const listDeals = (
  l: Locale,
  w: string,
  stage: string,
  cursor: string | null,
  s: AbortSignal,
) => request<Page<Deal>>(l, w, `/v1/deals${query(stage, cursor)}`, s);
export const getDeal = (l: Locale, w: string, id: string, s: AbortSignal) =>
  request<Deal>(l, w, `/v1/deals/${idPath(id)}`, s);
export const getActivity = (
  l: Locale,
  w: string,
  id: string,
  cursor: string | null,
  s: AbortSignal,
) =>
  request<Page<Activity>>(
    l,
    w,
    `/v1/deals/${idPath(id)}/activity${query(undefined, cursor)}`,
    s,
  );
export const moveDeal = (
  l: Locale,
  w: string,
  id: string,
  stage: string,
  etag: string,
  key: string,
  s: AbortSignal,
) =>
  request<{
    id: string;
    version: number;
    stage_code: string;
    updated_at: string;
  }>(
    l,
    w,
    `/v1/deals/${idPath(id)}/stage`,
    s,
    "PATCH",
    { stage_code: stage },
    etag,
    key,
  );
export const convertLead = (
  l: Locale,
  w: string,
  id: string,
  title: string,
  key: string,
  s: AbortSignal,
) =>
  request<{ id: string }>(
    l,
    w,
    `/v1/leads/${idPath(id)}/deal`,
    s,
    "POST",
    { title },
    undefined,
    key,
  );
export function cursorFromLink(link: string | null): string | null {
  if (!link) return null;
  try {
    const url = new URL(link, window.location.origin);
    return url.origin === window.location.origin
      ? url.searchParams.get("cursor")
      : null;
  } catch {
    return null;
  }
}
