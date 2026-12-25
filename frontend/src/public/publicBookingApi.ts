import type { Locale } from "../i18n/messages";
import { csrfToken, currentSession } from "../session/api";
import type {
  AvailableSlot,
  AppointmentAvailability,
} from "../workspaces/appointmentAvailabilityApi";
import type { ProfileOffering, LocalizedText } from "../workspaces/catalogApi";

export type PublicBookingPolicy = {
  allow_guest_booking: boolean;
  approval_required: boolean;
};
export type PublicAppointment = {
  id: string;
  service_id: string;
  provider_id: string;
  location_id: string;
  starts_at: string;
  ends_at: string;
  time_zone: string;
  status: "requested" | "confirmed";
  approval_expires_at: string | null;
  version: number;
};
export class PublicBookingError extends Error {
  constructor(
    public code: string,
    public retryAfter = 0,
  ) {
    super(code);
  }
}
const uuid =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const utc = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z$/;
const local = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?[+-]\d{2}:\d{2}$/;
function base(slug: string) {
  return `/v1/public/profiles/${encodeURIComponent(slug)}`;
}
async function responseData(response: Response): Promise<unknown> {
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const body = data as { code?: string } | null;
    throw new PublicBookingError(
      typeof body?.code === "string" ? body.code : "transport_error",
      Math.max(0, Number(response.headers.get("Retry-After")) || 0),
    );
  }
  return data;
}
export async function publicBookingPolicy(
  locale: Locale,
  slug: string,
  signal: AbortSignal,
): Promise<PublicBookingPolicy> {
  const response = await fetch(base(slug) + "/appointment_booking", {
    credentials: "same-origin",
    cache: "no-store",
    signal,
    headers: { "Accept-Language": locale },
  });
  const data = (await responseData(response)) as PublicBookingPolicy;
  if (
    typeof data?.allow_guest_booking !== "boolean" ||
    typeof data.approval_required !== "boolean"
  )
    throw new PublicBookingError("transport_error");
  return data;
}
export function publicOfferingTriples(profile: ProfileOffering) {
  return profile.providers.flatMap((provider) =>
    provider.assignments.flatMap((assignment) => {
      const service = profile.services.find(
        (item) =>
          item.id === assignment.service_id &&
          item.booking_model === "appointment",
      );
      const location = profile.locations.find(
        (item) => item.id === assignment.location_id,
      );
      if (!service || !location) return [];
      return [
        {
          service_id: service.id,
          provider_id: provider.id,
          location_id: location.id,
          service_name: service.name,
          provider_name: provider.display_name,
          location_name: location.name,
          time_zone: location.time_zone,
        },
      ];
    }),
  );
}
export type PublicOffering = ReturnType<typeof publicOfferingTriples>[number];
export async function publicAvailability(
  locale: Locale,
  slug: string,
  selected: PublicOffering,
  date: string,
  signal: AbortSignal,
): Promise<AppointmentAvailability> {
  const query = new URLSearchParams({
    service_id: selected.service_id,
    provider_id: selected.provider_id,
    location_id: selected.location_id,
    date,
  });
  const response = await fetch(
    base(slug) + "/appointment_availability?" + query,
    {
      credentials: "same-origin",
      cache: "no-store",
      signal,
      headers: { "Accept-Language": locale },
    },
  );
  const result = (await responseData(response)) as AppointmentAvailability;
  if (
    result?.service_id !== selected.service_id ||
    result.provider_id !== selected.provider_id ||
    result.location_id !== selected.location_id ||
    result.date !== date ||
    result.time_zone !== selected.time_zone ||
    !Array.isArray(result.slots) ||
    result.slots.length > 200 ||
    !result.slots.every(
      (slot: AvailableSlot) =>
        utc.test(slot.starts_at) &&
        utc.test(slot.ends_at) &&
        local.test(slot.local_starts_at) &&
        local.test(slot.local_ends_at) &&
        Date.parse(slot.local_starts_at) === Date.parse(slot.starts_at) &&
        Date.parse(slot.local_ends_at) === Date.parse(slot.ends_at),
    )
  )
    throw new PublicBookingError("transport_error");
  return result;
}
export function publicBookingKey() {
  return crypto.randomUUID();
}
export function guestManagementCode() {
  return Array.from(crypto.getRandomValues(new Uint8Array(32)), (byte) =>
    byte.toString(16).padStart(2, "0"),
  ).join("");
}
export async function createPublicAppointment(
  locale: Locale,
  slug: string,
  input: {
    service_id: string;
    provider_id: string;
    location_id: string;
    starts_at: string;
    identity: "guest" | "account";
    full_name: string;
    email?: string;
    management_code?: string;
  },
  key: string,
): Promise<PublicAppointment> {
  const session = await currentSession(locale);
  if ((input.identity === "account") !== !!session)
    throw new PublicBookingError("authentication_required");
  const token = await csrfToken(locale);
  const response = await fetch(base(slug) + "/appointments", {
    method: "POST",
    credentials: "same-origin",
    cache: "no-store",
    headers: {
      "Accept-Language": locale,
      "Content-Type": "application/json",
      "X-CSRFToken": token,
      "Idempotency-Key": key,
    },
    body: JSON.stringify(input),
  });
  const appointment = (await responseData(response)) as PublicAppointment;
  if (
    !appointment ||
    !uuid.test(appointment.id) ||
    appointment.service_id !== input.service_id ||
    appointment.provider_id !== input.provider_id ||
    appointment.location_id !== input.location_id ||
    appointment.starts_at !== input.starts_at ||
    !utc.test(appointment.starts_at) ||
    !utc.test(appointment.ends_at) ||
    typeof appointment.time_zone !== "string" ||
    !["requested", "confirmed"].includes(appointment.status) ||
    (appointment.approval_expires_at !== null &&
      !utc.test(appointment.approval_expires_at)) ||
    (appointment.status === "requested") !==
      (appointment.approval_expires_at !== null) ||
    appointment.version !== 1
  )
    throw new PublicBookingError("transport_error");
  return appointment;
}
export function localized(value: LocalizedText, locale: Locale): string {
  return (
    value[locale]?.trim() || value[locale === "ar" ? "en" : "ar"]?.trim() || ""
  );
}

export async function reschedulePublicAppointment(
  locale: Locale,
  slug: string,
  appointmentId: string,
  input: {
    starts_at: string;
    identity: "guest" | "account";
    management_code?: string;
  },
  key: string,
): Promise<PublicAppointment> {
  const session = await currentSession(locale);
  if ((input.identity === "account") !== !!session)
    throw new PublicBookingError("authentication_required");
  const token = await csrfToken(locale);
  const response = await fetch(
    `${base(slug)}/appointments/${encodeURIComponent(appointmentId)}/reschedule`,
    {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Accept-Language": locale,
        "Content-Type": "application/json",
        "X-CSRFToken": token,
        "Idempotency-Key": key,
      },
      body: JSON.stringify(input),
    },
  );
  const appointment = (await responseData(response)) as PublicAppointment;
  if (
    !appointment ||
    !uuid.test(appointment.id) ||
    appointment.id !== appointmentId ||
    !utc.test(appointment.starts_at) ||
    !utc.test(appointment.ends_at) ||
    typeof appointment.time_zone !== "string" ||
    !["requested", "confirmed"].includes(appointment.status) ||
    (appointment.approval_expires_at !== null &&
      !utc.test(appointment.approval_expires_at)) ||
    !Number.isInteger(appointment.version) ||
    appointment.version < 2
  )
    throw new PublicBookingError("transport_error");
  return appointment;
}

export async function cancelPublicAppointment(
  locale: Locale,
  slug: string,
  appointmentId: string,
  input: {
    identity: "guest" | "account";
    management_code?: string;
  },
  key: string,
): Promise<PublicAppointment> {
  const session = await currentSession(locale);
  if ((input.identity === "account") !== !!session)
    throw new PublicBookingError("authentication_required");
  const token = await csrfToken(locale);
  const response = await fetch(
    `${base(slug)}/appointments/${encodeURIComponent(appointmentId)}/cancel`,
    {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        "Accept-Language": locale,
        "Content-Type": "application/json",
        "X-CSRFToken": token,
        "Idempotency-Key": key,
      },
      body: JSON.stringify(input),
    },
  );
  const appointment = (await responseData(response)) as PublicAppointment;
  if (
    !appointment ||
    !uuid.test(appointment.id) ||
    appointment.id !== appointmentId ||
    (appointment.status as string) !== "cancelled" ||
    !Number.isInteger(appointment.version) ||
    appointment.version < 2
  )
    throw new PublicBookingError("transport_error");
  return appointment;
}
