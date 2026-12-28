import { webhookMessages, type Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

const eventLabelKeys = {
  "workspace.created": "eventWorkspaceCreated",
  "workspace.updated": "eventWorkspaceUpdated",
  "schedule.updated": "eventScheduleUpdated",
  "schedule_exception.created": "eventExceptionCreated",
  "schedule_exception.updated": "eventExceptionUpdated",
  "booking_policy.updated": "bookingPolicyUpdated",
  "appointment_buffer.updated": "appointmentBufferUpdated",
  "appointment.created": "appointmentCreated",
  "lead.created": "leadCreated",
  "lead.updated": "leadUpdated",
  "deal.created": "dealCreated",
  "deal.stage_changed": "dealStageChanged",
  "pipeline.updated": "pipelineUpdated",
  "follow_up.created": "followUpCreated",
  "follow_up.updated": "followUpUpdated",
  "follow_up.completed": "followUpCompleted",
  "follow_up.cancelled": "followUpCancelled",
  "billing_record.issued": "billingRecordIssued",
  "billing_record.voided": "billingRecordVoided",
  "payment.initiated": "paymentInitiated",
  "payment.succeeded": "paymentSucceeded",
  "payment.failed": "paymentFailed",
  "payment.refunded": "paymentRefunded",
} as const;

export type WebhookEventType = keyof typeof eventLabelKeys;
export const webhookEventTypes = Object.keys(
  eventLabelKeys,
) as WebhookEventType[];

export function webhookEventName(locale: Locale, event: string) {
  if (!Object.hasOwn(eventLabelKeys, event)) return event;
  return webhookMessages[locale][eventLabelKeys[event as WebhookEventType]];
}

export type WebhookEndpoint = {
  id: string;
  workspace_id: string;
  label: string;
  url: string;
  event_types: string[];
  status: "active" | "disabled";
  signing_secret_prefix: string;
  signing_secret_overlap_until: string | null;
  created_at: string;
  updated_at: string;
};

export type WebhookEndpointPage = {
  results: WebhookEndpoint[];
  next: string | null;
  previous: string | null;
};

export type WebhookCommand =
  | {
      action: "create";
      label: string;
      url: string;
      event_types: WebhookEventType[];
      key: string;
    }
  | {
      action: "rotate_secret";
      id: string;
      key: string;
    }
  | {
      action: "disable" | "enable";
      id: string;
    };

export class WebhookError extends Error {
  constructor(
    public code: string,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

const base = "/v1/webhook_endpoints";

async function request(
  locale: Locale,
  workspace: string,
  path: string,
  signal: AbortSignal,
  options: RequestInit = {},
) {
  try {
    const response = await fetch(base + path, {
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
      throw new WebhookError(
        code,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return {
      data,
      replayed: response.headers.get("Idempotent-Replayed") === "true",
    };
  } catch (error) {
    if (error instanceof WebhookError || signal.aborted) throw error;
    throw new WebhookError("transport_error");
  }
}

function validEndpoint(
  value: unknown,
  workspace: string,
): value is WebhookEndpoint {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    [
      "id",
      "label",
      "url",
      "signing_secret_prefix",
      "created_at",
      "updated_at",
    ].every((key) => typeof row[key] === "string") &&
    (row.signing_secret_overlap_until === null ||
      typeof row.signing_secret_overlap_until === "string") &&
    ["active", "disabled"].includes(String(row.status)) &&
    Array.isArray(row.event_types) &&
    row.event_types.every((event) => typeof event === "string")
  );
}

function cursorFromLink(link: string | null) {
  if (!link) return null;
  const url = new URL(link, window.location.origin);
  if (url.origin !== window.location.origin || url.pathname !== base)
    throw new WebhookError("transport_error");
  const cursor = url.searchParams.get("cursor");
  if (!cursor) throw new WebhookError("transport_error");
  return cursor;
}

export async function listWebhooks(
  locale: Locale,
  workspace: string,
  cursor: string | null,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({ limit: "25" });
  if (cursor) params.set("cursor", cursor);
  const { data } = await request(locale, workspace, "?" + params, signal);
  const page = data as WebhookEndpointPage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) => validEndpoint(row, workspace))
  )
    throw new WebhookError("transport_error");
  return {
    results: page.results,
    next: cursorFromLink(page.next),
    previous: cursorFromLink(page.previous),
  };
}

export async function manageWebhook(
  locale: Locale,
  workspace: string,
  command: WebhookCommand,
  signal: AbortSignal,
) {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const path =
    command.action === "create" ? "" : "/" + command.id + "/" + command.action;
  const key = "key" in command ? command.key : undefined;
  const { data, replayed } = await request(locale, workspace, path, signal, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": csrf,
      ...(key ? { "Idempotency-Key": key } : {}),
    },
    body: JSON.stringify(
      command.action === "create"
        ? {
            label: command.label,
            url: command.url,
            event_types: command.event_types,
          }
        : {},
    ),
  });
  if (!validEndpoint(data, workspace))
    throw new WebhookError("transport_error");
  const secret = (data as WebhookEndpoint & { signing_secret?: unknown })
    .signing_secret;
  if (
    secret != null &&
    (typeof secret !== "string" || !/^whsec_[A-Za-z0-9_-]{43}$/.test(secret))
  )
    throw new WebhookError("transport_error");
  const expectsSecret =
    command.action === "create" || command.action === "rotate_secret";
  if (
    (expectsSecret && (replayed ? secret != null : !secret)) ||
    (!expectsSecret && secret != null)
  )
    throw new WebhookError("transport_error");
  return {
    metadata: data,
    secret: typeof secret === "string" ? secret : null,
    replayed,
  };
}
