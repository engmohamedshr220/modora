import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";
import type { OrderLineItem, OrderStatus } from "../workspaces/ordersApi";

export type PublicMenuItem = {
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
  is_available: boolean;
  location_id: string | null;
};

export type PublicMenuResponse = {
  profile_slug: string;
  currency: string;
  items: PublicMenuItem[];
};

export type PublicOrderSubmitPayload = {
  items: Array<{ menu_item_id: string; quantity: number }>;
  guest_name: string;
  guest_phone: string;
  guest_email: string;
  notes: string;
  account_recovery?: boolean;
};

export type RecoverablePublicOrderSummary = {
  id: string;
  order_number: string;
  status: OrderStatus;
};

export type PublicOrderCreatedResponse = {
  id: string;
  order_number: string;
  status: OrderStatus;
  currency: string;
  subtotal_minor: number;
  total_minor: number;
  item_count: number;
  line_items: OrderLineItem[];
  submitted_at: string;
  updated_at: string;
  public_status_token?: string;
};

export type PublicOrderStatusResponse = {
  id: string;
  order_number: string;
  status: OrderStatus;
  currency: string;
  subtotal_minor: number;
  total_minor: number;
  item_count: number;
  line_items: OrderLineItem[];
  submitted_at: string;
  confirmed_at: string | null;
  preparing_at: string | null;
  ready_at: string | null;
  completed_at: string | null;
  cancelled_at: string | null;
  updated_at: string;
};

export class PublicOrderError extends Error {
  constructor(
    public code: string,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

function base(slug: string): string {
  return `/v1/public/profiles/${encodeURIComponent(slug)}`;
}

async function parsePublicResponse<T>(
  response: Response,
): Promise<{ data: T; replayed: boolean }> {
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
    const body = (data ?? {}) as { code?: unknown };
    throw new PublicOrderError(
      typeof body.code === "string" ? body.code : "transport_error",
      response.status,
      Math.max(0, Number(response.headers.get("Retry-After")) || 0),
    );
  }
  return {
    data: data as T,
    replayed: response.headers.get("Idempotent-Replayed") === "true",
  };
}

export async function fetchPublicMenu(
  locale: Locale,
  slug: string,
  signal?: AbortSignal,
): Promise<PublicMenuResponse | null> {
  try {
    const response = await fetch(`${base(slug)}/menu`, {
      credentials: "same-origin",
      cache: "no-store",
      signal,
      headers: {
        Accept: "application/json",
        "Accept-Language": locale,
      },
    });
    if (response.status === 404) return null;
    const { data } = await parsePublicResponse<PublicMenuResponse>(response);
    return {
      profile_slug: data.profile_slug,
      currency: data.currency,
      items: Array.isArray(data.items) ? data.items : [],
    };
  } catch (error) {
    if (
      error instanceof PublicOrderError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new PublicOrderError("transport_error");
  }
}

export async function submitPublicOrder(
  locale: Locale,
  slug: string,
  payload: PublicOrderSubmitPayload,
  idempotencyKey: string,
  signal?: AbortSignal,
): Promise<{ order: PublicOrderCreatedResponse; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  try {
    const response = await fetch(`${base(slug)}/orders`, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      signal,
      headers: {
        Accept: "application/json",
        "Accept-Language": locale,
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "Idempotency-Key": idempotencyKey,
      },
      body: JSON.stringify(payload),
    });
    const { data, replayed } =
      await parsePublicResponse<PublicOrderCreatedResponse>(response);
    return { order: data, replayed };
  } catch (error) {
    if (
      error instanceof PublicOrderError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new PublicOrderError("transport_error");
  }
}

export async function fetchPublicOrderStatus(
  locale: Locale,
  slug: string,
  orderId: string,
  statusToken: string,
  signal?: AbortSignal,
): Promise<PublicOrderStatusResponse> {
  try {
    const response = await fetch(
      `${base(slug)}/orders/${encodeURIComponent(orderId)}`,
      {
        credentials: "same-origin",
        cache: "no-store",
        signal,
        headers: {
          Accept: "application/json",
          "Accept-Language": locale,
          "X-Order-Token": statusToken,
        },
      },
    );
    const { data } =
      await parsePublicResponse<PublicOrderStatusResponse>(response);
    return data;
  } catch (error) {
    if (
      error instanceof PublicOrderError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new PublicOrderError("transport_error");
  }
}

export async function fetchRecoverablePublicOrders(
  locale: Locale,
  slug: string,
  signal?: AbortSignal,
): Promise<RecoverablePublicOrderSummary[] | null> {
  try {
    const response = await fetch(`${base(slug)}/orders`, {
      credentials: "same-origin",
      cache: "no-store",
      signal,
      headers: {
        Accept: "application/json",
        "Accept-Language": locale,
      },
    });
    if (response.status === 401 || response.status === 404) return null;
    const { data } = await parsePublicResponse<{
      results?: RecoverablePublicOrderSummary[];
    }>(response);
    return Array.isArray(data.results) ? data.results : [];
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    return null;
  }
}

export async function recoverPublicOrder(
  locale: Locale,
  slug: string,
  orderId: string,
  signal?: AbortSignal,
): Promise<PublicOrderCreatedResponse> {
  const csrf = await csrfToken(locale);
  try {
    const response = await fetch(
      `${base(slug)}/orders/${encodeURIComponent(orderId)}/recover`,
      {
        method: "POST",
        credentials: "same-origin",
        cache: "no-store",
        signal,
        headers: {
          Accept: "application/json",
          "Accept-Language": locale,
          "X-CSRFToken": csrf,
        },
      },
    );
    const { data } =
      await parsePublicResponse<PublicOrderCreatedResponse>(response);
    return data;
  } catch (error) {
    if (
      error instanceof PublicOrderError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new PublicOrderError("transport_error");
  }
}
