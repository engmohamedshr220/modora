import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";
import { CatalogError, requestCatalog } from "./catalogApi";

export type ReservationIntent = {
  service_id: string;
  provider_id: string;
  location_id: string;
  customer_id: string;
  starts_at: string;
  resource_ids?: string[];
};

export type RecordedAppointment = ReservationIntent & {
  id: string;
  ends_at: string;
  time_zone: string;
  status: "confirmed";
  source: "dashboard";
  version: number;
};

const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export async function reserveAppointment(
  locale: Locale,
  workspace: string,
  intent: ReservationIntent,
  key: string,
  signal: AbortSignal,
): Promise<RecordedAppointment> {
  const csrf = await csrfToken(locale);
  const body: ReservationIntent = {
    service_id: intent.service_id,
    provider_id: intent.provider_id,
    location_id: intent.location_id,
    customer_id: intent.customer_id,
    starts_at: intent.starts_at,
    ...(intent.resource_ids && intent.resource_ids.length > 0
      ? { resource_ids: [...intent.resource_ids].sort() }
      : {}),
  };
  const { data, etag } = await requestCatalog(
    "/v1/appointments",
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
      body: JSON.stringify(body),
    },
  );
  const appointment = data as RecordedAppointment | null;
  if (
    !appointment ||
    !uuid.test(appointment.id) ||
    appointment.status !== "confirmed" ||
    appointment.source !== "dashboard" ||
    appointment.version !== 1 ||
    etag !== '"v1"' ||
    typeof appointment.time_zone !== "string" ||
    !(Date.parse(appointment.ends_at) > Date.parse(intent.starts_at)) ||
    appointment.service_id !== intent.service_id ||
    appointment.provider_id !== intent.provider_id ||
    appointment.location_id !== intent.location_id ||
    appointment.customer_id !== intent.customer_id ||
    appointment.starts_at !== intent.starts_at ||
    (appointment.resource_ids !== undefined &&
      (!Array.isArray(appointment.resource_ids) ||
        !appointment.resource_ids.every(
          (id) => typeof id === "string" && uuid.test(id),
        )))
  )
    throw new CatalogError("transport_error");
  return appointment;
}
