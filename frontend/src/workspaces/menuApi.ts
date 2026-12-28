import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const MENU_ITEM_STATUSES = ["draft", "published", "archived"] as const;
export type MenuItemStatus = (typeof MENU_ITEM_STATUSES)[number];

export type MenuItem = {
  id: string;
  name_en: string;
  name_ar: string;
  description_en: string;
  description_ar: string;
  category_en: string;
  category_ar: string;
  display_order: number;
  price_minor: number;
  currency: string;
  status: MenuItemStatus;
  is_available: boolean;
  location_id: string | null;
  branch_id: string | null;
  department_id: string | null;
  version: number;
  published_at: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};

export type MenuItemPage = {
  items: MenuItem[];
  next_cursor: string | null;
};

export type MenuItemCreatePayload = {
  name_en: string;
  name_ar: string;
  description_en: string;
  description_ar: string;
  category_en: string;
  category_ar: string;
  display_order: number;
  price_minor: number;
  currency: string;
  is_available: boolean;
  location_id: string | null;
  branch_id?: string | null;
  department_id?: string | null;
};

export type MenuItemUpdatePayload = Partial<MenuItemCreatePayload>;

const menuErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "precondition_required",
  "precondition_failed",
  "stale_version",
  "invalid_state_transition",
  "rate_limited",
  "service_unavailable",
] as const;

export type MenuErrorCode = (typeof menuErrorCodes)[number] | "transport_error";

export class MenuApiError extends Error {
  constructor(
    public code: MenuErrorCode,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): MenuErrorCode {
  return (
    menuErrorCodes.find((candidate) => candidate === value) ?? "transport_error"
  );
}

async function menuRequest<T>(
  path: string,
  locale: Locale,
  workspaceId: string,
  options: RequestInit = {},
): Promise<{ data: T; etag: string | null }> {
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
      throw new MenuApiError(
        parseErrorCode(problem.code),
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return {
      data: data as T,
      etag: response.headers.get("ETag"),
    };
  } catch (error) {
    if (
      error instanceof MenuApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new MenuApiError("transport_error");
  }
}

function normalizePage(data: unknown): MenuItemPage {
  const payload = (data ?? {}) as {
    items?: unknown;
    next_cursor?: unknown;
  };
  return {
    items: Array.isArray(payload.items) ? (payload.items as MenuItem[]) : [],
    next_cursor:
      typeof payload.next_cursor === "string" ? payload.next_cursor : null,
  };
}

export async function listMenuItems(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: MenuItemStatus;
    isAvailable?: boolean;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<MenuItemPage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.isAvailable !== undefined)
    params.set("is_available", String(options.isAvailable));
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await menuRequest<unknown>(
    `/v1/menu_items${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage(data);
}

export async function getMenuItem(
  locale: Locale,
  workspaceId: string,
  itemId: string,
  signal?: AbortSignal,
): Promise<{ item: MenuItem; etag: string }> {
  const { data, etag } = await menuRequest<MenuItem>(
    `/v1/menu_items/${encodeURIComponent(itemId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    item: data,
    etag: etag ?? `"${data.version}"`,
  };
}

export async function createMenuItem(
  locale: Locale,
  workspaceId: string,
  payload: MenuItemCreatePayload,
  signal?: AbortSignal,
): Promise<{ item: MenuItem; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag } = await menuRequest<MenuItem>(
    "/v1/menu_items",
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return {
    item: data,
    etag: etag ?? `"${data.version}"`,
  };
}

export async function updateMenuItem(
  locale: Locale,
  workspaceId: string,
  itemId: string,
  payload: MenuItemUpdatePayload,
  etag: string,
  signal?: AbortSignal,
): Promise<{ item: MenuItem; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag: nextEtag } = await menuRequest<MenuItem>(
    `/v1/menu_items/${encodeURIComponent(itemId)}`,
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

export async function transitionMenuItem(
  locale: Locale,
  workspaceId: string,
  itemId: string,
  action: "publish" | "unpublish" | "archive",
  etag: string,
  signal?: AbortSignal,
): Promise<{ item: MenuItem; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag: nextEtag } = await menuRequest<MenuItem>(
    `/v1/menu_items/${encodeURIComponent(itemId)}/${action}`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "X-CSRFToken": csrf,
        "If-Match": etag,
      },
      signal,
    },
  );
  return {
    item: data,
    etag: nextEtag ?? `"${data.version}"`,
  };
}
