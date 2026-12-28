import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const ORDER_STATUSES = [
  "submitted",
  "confirmed",
  "preparing",
  "ready",
  "completed",
  "cancelled",
] as const;

export type OrderStatus = (typeof ORDER_STATUSES)[number];
export type OrderSource = "dashboard" | "api" | "public";
export type OrderTransitionAction =
  "confirm" | "prepare" | "ready" | "complete" | "cancel";

export type OrderLineItem = {
  id: string;
  menu_item_id: string;
  name_en_snapshot: string;
  name_ar_snapshot: string;
  unit_price_minor_snapshot: number;
  quantity: number;
  line_total_minor: number;
  currency: string;
  sort_order: number;
};

export type OrderRecord = {
  id: string;
  order_number: string;
  status: OrderStatus;
  source: OrderSource;
  currency: string;
  subtotal_minor: number;
  total_minor: number;
  item_count: number;
  customer_id: string | null;
  guest_name: string;
  guest_phone: string;
  guest_email: string;
  notes: string;
  location_id: string | null;
  branch_id: string | null;
  department_id: string | null;
  billing_record_id: string | null;
  line_items: OrderLineItem[];
  submitted_at: string;
  confirmed_at: string | null;
  preparing_at: string | null;
  ready_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  cancellation_reason: string;
  version: number;
  created_at: string;
  updated_at: string;
};

export type OrderPage = {
  items: OrderRecord[];
  next_cursor: string | null;
};

export type OrderItemInput = {
  menu_item_id: string;
  quantity: number;
};

export type OrderCreatePayload = {
  items: OrderItemInput[];
  customer_id?: string | null;
  guest_name?: string;
  guest_phone?: string;
  guest_email?: string;
  notes?: string;
  location_id?: string | null;
  branch_id?: string | null;
  department_id?: string | null;
  billing_record_id?: string | null;
};

const orderErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "precondition_required",
  "precondition_failed",
  "stale_version",
  "invalid_state_transition",
  "menu_item_unavailable",
  "idempotency_key_required",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "rate_limited",
  "service_unavailable",
] as const;

export type OrderErrorCode =
  (typeof orderErrorCodes)[number] | "transport_error";

export class OrdersApiError extends Error {
  constructor(
    public code: OrderErrorCode,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): OrderErrorCode {
  return (
    orderErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

async function orderRequest<T>(
  path: string,
  locale: Locale,
  workspaceId: string,
  options: RequestInit = {},
): Promise<{ data: T; etag: string | null; replayed: boolean }> {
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
      throw new OrdersApiError(
        parseErrorCode(problem.code),
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return {
      data: data as T,
      etag: response.headers.get("ETag"),
      replayed: response.headers.get("Idempotent-Replayed") === "true",
    };
  } catch (error) {
    if (
      error instanceof OrdersApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new OrdersApiError("transport_error");
  }
}

function normalizePage(data: unknown): OrderPage {
  const payload = (data ?? {}) as {
    items?: unknown;
    next_cursor?: unknown;
  };
  return {
    items: Array.isArray(payload.items) ? (payload.items as OrderRecord[]) : [],
    next_cursor:
      typeof payload.next_cursor === "string" ? payload.next_cursor : null,
  };
}

export async function listOrders(
  locale: Locale,
  workspaceId: string,
  options: {
    status?: OrderStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<OrderPage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await orderRequest<unknown>(
    `/v1/orders${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return normalizePage(data);
}

export async function getOrder(
  locale: Locale,
  workspaceId: string,
  orderId: string,
  signal?: AbortSignal,
): Promise<{ order: OrderRecord; etag: string }> {
  const { data, etag } = await orderRequest<OrderRecord>(
    `/v1/orders/${encodeURIComponent(orderId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    order: data,
    etag: etag ?? `"${data.version}"`,
  };
}

export async function createOrder(
  locale: Locale,
  workspaceId: string,
  payload: OrderCreatePayload,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<{ order: OrderRecord; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const { data, etag, replayed } = await orderRequest<OrderRecord>(
    "/v1/orders",
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
      signal,
    },
  );
  return {
    order: data,
    etag: etag ?? `"${data.version}"`,
    replayed,
  };
}

export async function transitionOrder(
  locale: Locale,
  workspaceId: string,
  orderId: string,
  action: OrderTransitionAction,
  etag: string,
  options: {
    reason?: string;
    idempotencyKey?: string;
    signal?: AbortSignal;
  } = {},
): Promise<{ order: OrderRecord; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const body =
    action === "cancel" ? { reason: options.reason?.trim() ?? "" } : {};
  const {
    data,
    etag: nextEtag,
    replayed,
  } = await orderRequest<OrderRecord>(
    `/v1/orders/${encodeURIComponent(orderId)}/${action}`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(options.idempotencyKey
          ? { "Idempotency-Key": options.idempotencyKey }
          : {}),
      },
      body: JSON.stringify(body),
      signal: options.signal,
    },
  );
  return {
    order: data,
    etag: nextEtag ?? `"${data.version}"`,
    replayed,
  };
}
