import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export type LocalizedText = {
  ar?: string;
  en?: string;
};

export type ProfileStatus = "draft" | "published";

export type ProfileRecord = {
  id: string;
  workspace_id: string;
  slug: string;
  display_name: LocalizedText;
  headline: LocalizedText;
  bio: LocalizedText;
  status: ProfileStatus;
  published_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type ProfileSnapshot = {
  profile: ProfileRecord;
  etag: string;
};

export type ProfilePatch = {
  slug: string;
  display_name: LocalizedText;
  headline?: LocalizedText;
  bio?: LocalizedText;
};

export type PublicProfileSummary = {
  id: string;
  slug: string;
  display_name: LocalizedText;
  headline: LocalizedText;
  bio: LocalizedText;
  status: ProfileStatus;
  published_at: string | null;
  updated_at: string;
};

export type PublicLocationSummary = {
  id: string;
  name: LocalizedText;
  kind: LocationKind;
  time_zone: string;
  address: LocalizedText | null;
  meeting_instructions: LocalizedText | null;
};

export type PublicServiceSummary = {
  id: string;
  name: LocalizedText;
  description: LocalizedText;
  booking_model: BookingModel;
  duration_minutes: number;
  price_amount: string | null;
  currency: string;
};

export type PublicProviderAssignment = {
  service_id: string;
  location_id: string;
};

export type PublicProviderSummary = {
  id: string;
  display_name: LocalizedText;
  assignments: PublicProviderAssignment[];
};

export type ProfileOffering = {
  profile: PublicProfileSummary;
  locations: PublicLocationSummary[];
  services: PublicServiceSummary[];
  providers: PublicProviderSummary[];
};

export type LocationKind = "physical" | "virtual";

export type LocationRecord = {
  id: string;
  workspace_id: string;
  name: LocalizedText;
  kind: LocationKind;
  time_zone: string;
  address: LocalizedText | null;
  meeting_instructions: LocalizedText | null;
  is_active: boolean;
  is_public: boolean;
  branch_id?: string | null;
  department_id?: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type LocationSnapshot = {
  location: LocationRecord;
  etag: string;
};

export type LocationPage = {
  results: LocationRecord[];
  next: string | null;
  previous: string | null;
};

export type LocationInput = {
  name: LocalizedText;
  kind: LocationKind;
  time_zone: string;
  address?: LocalizedText | null;
  meeting_instructions?: LocalizedText | null;
  is_active?: boolean;
  is_public?: boolean;
  branch_id?: string | null;
  department_id?: string | null;
  key?: string;
};

export type LocationPatch = {
  name?: LocalizedText;
  kind?: LocationKind;
  time_zone?: string;
  address?: LocalizedText | null;
  meeting_instructions?: LocalizedText | null;
  is_active?: boolean;
  is_public?: boolean;
  branch_id?: string | null;
  department_id?: string | null;
  key?: string;
};

export type BookingModel = "appointment" | "capacity";

export type ServiceRecord = {
  id: string;
  workspace_id: string;
  name: LocalizedText;
  description: LocalizedText;
  booking_model: BookingModel;
  duration_minutes: number;
  price_amount: string | null;
  currency: string;
  is_active: boolean;
  is_public: boolean;
  branch_id?: string | null;
  department_id?: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

export type ServiceSnapshot = {
  service: ServiceRecord;
  etag: string;
};

export type ServicePage = {
  results: ServiceRecord[];
  next: string | null;
  previous: string | null;
};

export type ServiceInput = {
  name: LocalizedText;
  description?: LocalizedText;
  booking_model: BookingModel;
  duration_minutes: number;
  price_amount: string | null;
  currency: string;
  is_active?: boolean;
  is_public?: boolean;
  key?: string;
};

export type ServicePatch = {
  name?: LocalizedText;
  description?: LocalizedText;
  booking_model?: BookingModel;
  duration_minutes?: number;
  price_amount?: string | null;
  currency?: string;
  is_active?: boolean;
  is_public?: boolean;
  key?: string;
};

export type ProviderRecord = {
  id: string;
  workspace_id: string;
  membership_id: string | null;
  display_name: LocalizedText;
  is_active: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

export type ProviderSnapshot = {
  provider: ProviderRecord;
  etag: string;
};

export type ProviderPage = {
  results: ProviderRecord[];
  next: string | null;
  previous: string | null;
};

export type ProviderInput = {
  display_name: LocalizedText;
  membership_id?: string | null;
  link_current_member?: boolean;
  is_active?: boolean;
  key?: string;
};

export type ProviderPatch = {
  display_name?: LocalizedText;
  is_active?: boolean;
  key?: string;
};

export type ProviderAssignmentRecord = {
  id: string;
  workspace_id: string;
  provider_id: string;
  service_id: string;
  location_id: string;
  created_at: string;
};

export type ProviderAssignmentPage = {
  results: ProviderAssignmentRecord[];
  next: string | null;
  previous: string | null;
};

export type ProviderAssignmentInput = {
  provider_id: string;
  service_id: string;
  location_id: string;
  key?: string;
};

export type DepartmentProviderAssignmentRecord = {
  id: string;
  workspace_id: string;
  provider_id: string;
  branch_id: string;
  department_id: string;
  is_primary: boolean;
  version: number;
  created_at: string;
  updated_at: string;
};

export type DepartmentProviderAssignmentSnapshot = {
  assignment: DepartmentProviderAssignmentRecord;
  etag: string;
};

export type DepartmentProviderAssignmentPage = {
  results: DepartmentProviderAssignmentRecord[];
  next: string | null;
  previous: string | null;
};

export type DepartmentProviderAssignmentInput = {
  provider_id: string;
  branch_id: string;
  department_id: string;
  is_primary?: boolean;
  key?: string;
};

export type DepartmentProviderAssignmentPatch = {
  is_primary: boolean;
  key?: string;
};

export type CatalogFieldError = {
  field: string;
  message?: string;
};

export type ProfileFieldError = CatalogFieldError;

export class CatalogError extends Error {
  constructor(
    public code: string,
    public retryAfter = 0,
    public fields: string[] = [],
    public errors: CatalogFieldError[] = [],
  ) {
    super(code);
  }
}

export const ProfileError = CatalogError;

const profileBase = "/v1/profile";
const publicProfileBase = "/v1/public/profiles";
const locationsBase = "/v1/locations";
const servicesBase = "/v1/services";
const providersBase = "/v1/providers";
const providerAssignmentsBase = "/v1/provider_assignments";
const departmentProviderAssignmentsBase = "/v1/department_provider_assignments";

function validLocalizedText(value: unknown): value is LocalizedText {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const record = value as Record<string, unknown>;
  return (
    (record.ar === undefined || typeof record.ar === "string") &&
    (record.en === undefined || typeof record.en === "string")
  );
}

function validOptionalLocalizedText(
  value: unknown,
): value is LocalizedText | null {
  return value === null || validLocalizedText(value);
}

function validProfile(
  value: unknown,
  workspace: string,
): value is ProfileRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    ["id", "slug", "created_at", "updated_at"].every(
      (key) => typeof row[key] === "string",
    ) &&
    (row.status === "draft" || row.status === "published") &&
    (row.published_at === null || typeof row.published_at === "string") &&
    typeof row.version === "number" &&
    validLocalizedText(row.display_name) &&
    validLocalizedText(row.headline) &&
    validLocalizedText(row.bio)
  );
}

function validLocation(
  value: unknown,
  workspace: string,
): value is LocationRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    ["id", "time_zone", "created_at", "updated_at"].every(
      (key) => typeof row[key] === "string",
    ) &&
    (row.kind === "physical" || row.kind === "virtual") &&
    typeof row.is_active === "boolean" &&
    typeof row.is_public === "boolean" &&
    typeof row.version === "number" &&
    validLocalizedText(row.name) &&
    validOptionalLocalizedText(row.address) &&
    validOptionalLocalizedText(row.meeting_instructions)
  );
}

function validService(
  value: unknown,
  workspace: string,
): value is ServiceRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    ["id", "currency", "created_at", "updated_at"].every(
      (key) => typeof row[key] === "string",
    ) &&
    (row.booking_model === "appointment" || row.booking_model === "capacity") &&
    typeof row.duration_minutes === "number" &&
    (row.price_amount === null || typeof row.price_amount === "string") &&
    typeof row.is_active === "boolean" &&
    typeof row.is_public === "boolean" &&
    typeof row.version === "number" &&
    validLocalizedText(row.name) &&
    validLocalizedText(row.description)
  );
}

function validProvider(
  value: unknown,
  workspace: string,
): value is ProviderRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    ["id", "created_at", "updated_at"].every(
      (key) => typeof row[key] === "string",
    ) &&
    (row.membership_id === null || typeof row.membership_id === "string") &&
    typeof row.is_active === "boolean" &&
    typeof row.version === "number" &&
    validLocalizedText(row.display_name)
  );
}

function validProviderAssignment(
  value: unknown,
  workspace: string,
): value is ProviderAssignmentRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    ["id", "provider_id", "service_id", "location_id", "created_at"].every(
      (key) => typeof row[key] === "string",
    )
  );
}

function validDepartmentProviderAssignment(
  value: unknown,
  workspace: string,
): value is DepartmentProviderAssignmentRecord {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return (
    row.workspace_id === workspace &&
    [
      "id",
      "provider_id",
      "branch_id",
      "department_id",
      "created_at",
      "updated_at",
    ].every((key) => typeof row[key] === "string") &&
    typeof row.is_primary === "boolean" &&
    typeof row.version === "number"
  );
}

function parseErrors(data: unknown): CatalogFieldError[] {
  const raw = (data as { errors?: unknown })?.errors;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter(
      (item): item is { field: string; message?: string } =>
        Boolean(item) &&
        typeof item === "object" &&
        typeof (item as { field?: unknown }).field === "string",
    )
    .map((item) => ({
      field: item.field,
      ...(typeof item.message === "string" ? { message: item.message } : {}),
    }));
}

async function request(
  url: string,
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  options: RequestInit = {},
) {
  try {
    const response = await fetch(url, {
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
    if (!response.ok) {
      let data: unknown = null;
      try {
        data = await response.json();
      } catch {
        data = null;
      }
      const code = (data as { code?: string })?.code ?? "transport_error";
      const errors = parseErrors(data);
      throw new CatalogError(
        code,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
        errors.map((item) => item.field),
        errors,
      );
    }
    if (response.status === 204) {
      return {
        data: null,
        etag: response.headers.get("ETag"),
      };
    }
    const data: unknown = await response.json();
    return {
      data,
      etag: response.headers.get("ETag"),
    };
  } catch (error) {
    if (error instanceof CatalogError || signal.aborted) throw error;
    throw new CatalogError("transport_error");
  }
}

export { request as requestCatalog };

export async function fetchProfile(
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
): Promise<ProfileSnapshot | null> {
  try {
    const { data, etag } = await request(
      profileBase,
      locale,
      workspace,
      signal,
    );
    if (!validProfile(data, workspace)) {
      throw new CatalogError("transport_error");
    }
    return {
      profile: data,
      etag: etag ?? `"v${data.version}"`,
    };
  } catch (error) {
    if (error instanceof CatalogError && error.code === "not_found") {
      return null;
    }
    throw error;
  }
}

function validOffering(value: unknown): value is ProfileOffering {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  const prof = row.profile as Record<string, unknown> | undefined;
  return (
    Boolean(prof) &&
    typeof prof === "object" &&
    typeof prof?.id === "string" &&
    typeof prof?.slug === "string" &&
    (prof?.status === "draft" || prof?.status === "published") &&
    validLocalizedText(prof?.display_name) &&
    validLocalizedText(prof?.headline) &&
    validLocalizedText(prof?.bio) &&
    Array.isArray(row.locations) &&
    Array.isArray(row.services) &&
    Array.isArray(row.providers)
  );
}

export async function fetchProfilePreview(
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
): Promise<ProfileOffering> {
  const { data } = await request(
    `${profileBase}/preview`,
    locale,
    workspace,
    signal,
  );
  if (!validOffering(data)) {
    throw new CatalogError("transport_error");
  }
  return data;
}

export async function publishProfile(
  locale: Locale,
  workspace: string,
  key: string,
  signal: AbortSignal,
): Promise<ProfileSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { data, etag } = await request(
    `${profileBase}/publish`,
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
      body: JSON.stringify({}),
    },
  );
  if (!validProfile(data, workspace)) {
    throw new CatalogError("transport_error");
  }
  return {
    profile: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function unpublishProfile(
  locale: Locale,
  workspace: string,
  key: string,
  signal: AbortSignal,
): Promise<ProfileSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { data, etag } = await request(
    `${profileBase}/unpublish`,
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
      body: JSON.stringify({}),
    },
  );
  if (!validProfile(data, workspace)) {
    throw new CatalogError("transport_error");
  }
  return {
    profile: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function fetchPublicProfile(
  locale: Locale,
  slug: string,
  signal: AbortSignal,
): Promise<ProfileOffering | null> {
  try {
    const response = await fetch(
      `${publicProfileBase}/${encodeURIComponent(slug)}`,
      {
        signal,
        credentials: "same-origin",
        cache: "no-store",
        headers: { "Accept-Language": locale },
      },
    );
    const data: unknown = await response.json();
    if (response.status === 404) {
      return null;
    }
    if (!response.ok) {
      const code = (data as { code?: string })?.code ?? "transport_error";
      throw new CatalogError(
        code,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    if (!validOffering(data)) {
      throw new CatalogError("transport_error");
    }
    return data;
  } catch (error) {
    if (error instanceof CatalogError || signal.aborted) throw error;
    throw new CatalogError("transport_error");
  }
}

export async function saveProfile(
  locale: Locale,
  workspace: string,
  patch: ProfilePatch,
  etag: string | null,
  signal: AbortSignal,
): Promise<ProfileSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { data, etag: nextEtag } = await request(
    profileBase,
    locale,
    workspace,
    signal,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(etag ? { "If-Match": etag } : {}),
      },
      body: JSON.stringify(patch),
    },
  );
  if (!validProfile(data, workspace)) {
    throw new CatalogError("transport_error");
  }
  return {
    profile: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

function cursorFromLink(
  link: string | null,
  expectedPath: string = locationsBase,
): string | null {
  if (!link) return null;
  const url = new URL(link, window.location.origin);
  if (url.origin !== window.location.origin || url.pathname !== expectedPath) {
    throw new CatalogError("transport_error");
  }
  const cursor = url.searchParams.get("cursor");
  if (!cursor) throw new CatalogError("transport_error");
  return cursor;
}

export async function listLocations(
  locale: Locale,
  workspace: string,
  options: {
    cursor?: string | null;
    kind?: LocationKind | "";
    isActive?: boolean | null;
    isPublic?: boolean | null;
  },
  signal: AbortSignal,
): Promise<LocationPage> {
  const params = new URLSearchParams({ limit: "25" });
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.kind) params.set("kind", options.kind);
  if (options.isActive !== undefined && options.isActive !== null) {
    params.set("is_active", String(options.isActive));
  }
  if (options.isPublic !== undefined && options.isPublic !== null) {
    params.set("is_public", String(options.isPublic));
  }
  const { data } = await request(
    `${locationsBase}?${params}`,
    locale,
    workspace,
    signal,
  );
  const page = data as LocationPage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) => validLocation(row, workspace))
  ) {
    throw new CatalogError("transport_error");
  }
  return {
    results: page.results,
    next: cursorFromLink(page.next),
    previous: cursorFromLink(page.previous),
  };
}

export async function getLocation(
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
): Promise<LocationSnapshot> {
  const { data, etag } = await request(
    `${locationsBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
  );
  if (!validLocation(data, workspace) || data.id !== id) {
    throw new CatalogError("transport_error");
  }
  return {
    location: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function createLocation(
  locale: Locale,
  workspace: string,
  input: LocationInput,
  signal: AbortSignal,
): Promise<LocationSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = input;
  const { data, etag } = await request(
    locationsBase,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validLocation(data, workspace)) {
    throw new CatalogError("transport_error");
  }
  return {
    location: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function updateLocation(
  locale: Locale,
  workspace: string,
  id: string,
  patch: LocationPatch,
  etag: string,
  signal: AbortSignal,
): Promise<LocationSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = patch;
  const { data, etag: nextEtag } = await request(
    `${locationsBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validLocation(data, workspace) || data.id !== id) {
    throw new CatalogError("transport_error");
  }
  return {
    location: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

export async function listServices(
  locale: Locale,
  workspace: string,
  options: {
    cursor?: string | null;
    bookingModel?: BookingModel | "";
    isActive?: boolean | null;
    isPublic?: boolean | null;
  },
  signal: AbortSignal,
): Promise<ServicePage> {
  const params = new URLSearchParams({ limit: "25" });
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.bookingModel) params.set("booking_model", options.bookingModel);
  if (options.isActive !== undefined && options.isActive !== null) {
    params.set("is_active", String(options.isActive));
  }
  if (options.isPublic !== undefined && options.isPublic !== null) {
    params.set("is_public", String(options.isPublic));
  }
  const { data } = await request(
    `${servicesBase}?${params}`,
    locale,
    workspace,
    signal,
  );
  const page = data as ServicePage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) => validService(row, workspace))
  ) {
    throw new CatalogError("transport_error");
  }
  return {
    results: page.results,
    next: cursorFromLink(page.next, servicesBase),
    previous: cursorFromLink(page.previous, servicesBase),
  };
}

export async function getService(
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
): Promise<ServiceSnapshot> {
  const { data, etag } = await request(
    `${servicesBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
  );
  if (!validService(data, workspace) || data.id !== id) {
    throw new CatalogError("transport_error");
  }
  return {
    service: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function createService(
  locale: Locale,
  workspace: string,
  input: ServiceInput,
  signal: AbortSignal,
): Promise<ServiceSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = input;
  const { data, etag } = await request(
    servicesBase,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validService(data, workspace)) {
    throw new CatalogError("transport_error");
  }
  return {
    service: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function updateService(
  locale: Locale,
  workspace: string,
  id: string,
  patch: ServicePatch,
  etag: string,
  signal: AbortSignal,
): Promise<ServiceSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = patch;
  const { data, etag: nextEtag } = await request(
    `${servicesBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validService(data, workspace) || data.id !== id) {
    throw new CatalogError("transport_error");
  }
  return {
    service: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

export async function listProviders(
  locale: Locale,
  workspace: string,
  options: {
    cursor?: string | null;
    isActive?: boolean | null;
    branchId?: string;
    departmentId?: string;
  },
  signal: AbortSignal,
): Promise<ProviderPage> {
  const params = new URLSearchParams({ limit: "25" });
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.isActive !== undefined && options.isActive !== null) {
    params.set("is_active", String(options.isActive));
  }
  if (options.branchId) params.set("branch_id", options.branchId);
  if (options.departmentId) params.set("department_id", options.departmentId);
  const { data } = await request(
    `${providersBase}?${params}`,
    locale,
    workspace,
    signal,
  );
  const page = data as ProviderPage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) => validProvider(row, workspace))
  ) {
    throw new CatalogError("transport_error");
  }
  return {
    results: page.results,
    next: cursorFromLink(page.next, providersBase),
    previous: cursorFromLink(page.previous, providersBase),
  };
}

export async function getProvider(
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
): Promise<ProviderSnapshot> {
  const { data, etag } = await request(
    `${providersBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
  );
  if (!validProvider(data, workspace) || data.id !== id) {
    throw new CatalogError("transport_error");
  }
  return {
    provider: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function createProvider(
  locale: Locale,
  workspace: string,
  input: ProviderInput,
  signal: AbortSignal,
): Promise<ProviderSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = input;
  const { data, etag } = await request(
    providersBase,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validProvider(data, workspace)) {
    throw new CatalogError("transport_error");
  }
  return {
    provider: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function updateProvider(
  locale: Locale,
  workspace: string,
  id: string,
  patch: ProviderPatch,
  etag: string,
  signal: AbortSignal,
): Promise<ProviderSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = patch;
  const { data, etag: nextEtag } = await request(
    `${providersBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validProvider(data, workspace) || data.id !== id) {
    throw new CatalogError("transport_error");
  }
  return {
    provider: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

export async function listProviderAssignments(
  locale: Locale,
  workspace: string,
  options: {
    cursor?: string | null;
    providerId?: string;
    serviceId?: string;
    locationId?: string;
    branchId?: string;
    departmentId?: string;
  },
  signal: AbortSignal,
): Promise<ProviderAssignmentPage> {
  const params = new URLSearchParams({ limit: "25" });
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.providerId) params.set("provider_id", options.providerId);
  if (options.serviceId) params.set("service_id", options.serviceId);
  if (options.locationId) params.set("location_id", options.locationId);
  if (options.branchId) params.set("branch_id", options.branchId);
  if (options.departmentId) params.set("department_id", options.departmentId);
  const { data } = await request(
    `${providerAssignmentsBase}?${params}`,
    locale,
    workspace,
    signal,
  );
  const page = data as ProviderAssignmentPage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) => validProviderAssignment(row, workspace))
  ) {
    throw new CatalogError("transport_error");
  }
  return {
    results: page.results,
    next: cursorFromLink(page.next, providerAssignmentsBase),
    previous: cursorFromLink(page.previous, providerAssignmentsBase),
  };
}

export async function createProviderAssignment(
  locale: Locale,
  workspace: string,
  input: ProviderAssignmentInput,
  signal: AbortSignal,
): Promise<ProviderAssignmentRecord> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = input;
  const { data } = await request(
    providerAssignmentsBase,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validProviderAssignment(data, workspace)) {
    throw new CatalogError("transport_error");
  }
  return data;
}

export async function deleteProviderAssignment(
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
): Promise<void> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  await request(
    `${providerAssignmentsBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
    {
      method: "DELETE",
      headers: {
        "X-CSRFToken": csrf,
      },
    },
  );
}

export async function listDepartmentProviderAssignments(
  locale: Locale,
  workspace: string,
  options: {
    cursor?: string | null;
    providerId?: string;
    branchId?: string;
    departmentId?: string;
    isPrimary?: boolean | null;
    limit?: number;
  },
  signal: AbortSignal,
): Promise<DepartmentProviderAssignmentPage> {
  const params = new URLSearchParams({ limit: String(options.limit ?? 25) });
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.providerId) params.set("provider_id", options.providerId);
  if (options.branchId) params.set("branch_id", options.branchId);
  if (options.departmentId) params.set("department_id", options.departmentId);
  if (options.isPrimary !== undefined && options.isPrimary !== null) {
    params.set("is_primary", String(options.isPrimary));
  }
  const { data } = await request(
    `${departmentProviderAssignmentsBase}?${params}`,
    locale,
    workspace,
    signal,
  );
  const page = data as DepartmentProviderAssignmentPage;
  if (
    !Array.isArray(page?.results) ||
    !page.results.every((row) =>
      validDepartmentProviderAssignment(row, workspace),
    )
  ) {
    throw new CatalogError("transport_error");
  }
  return {
    results: page.results,
    next: cursorFromLink(page.next, departmentProviderAssignmentsBase),
    previous: cursorFromLink(page.previous, departmentProviderAssignmentsBase),
  };
}

export async function createDepartmentProviderAssignment(
  locale: Locale,
  workspace: string,
  input: DepartmentProviderAssignmentInput,
  signal: AbortSignal,
): Promise<DepartmentProviderAssignmentSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = input;
  const { data, etag } = await request(
    departmentProviderAssignmentsBase,
    locale,
    workspace,
    signal,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validDepartmentProviderAssignment(data, workspace)) {
    throw new CatalogError("transport_error");
  }
  return {
    assignment: data,
    etag: etag ?? `"v${data.version}"`,
  };
}

export async function updateDepartmentProviderAssignment(
  locale: Locale,
  workspace: string,
  id: string,
  patch: DepartmentProviderAssignmentPatch,
  etag: string,
  signal: AbortSignal,
): Promise<DepartmentProviderAssignmentSnapshot> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  const { key, ...body } = patch;
  const { data, etag: nextEtag } = await request(
    `${departmentProviderAssignmentsBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrf,
        "If-Match": etag,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: JSON.stringify(body),
    },
  );
  if (!validDepartmentProviderAssignment(data, workspace) || data.id !== id) {
    throw new CatalogError("transport_error");
  }
  return {
    assignment: data,
    etag: nextEtag ?? `"v${data.version}"`,
  };
}

export async function deleteDepartmentProviderAssignment(
  locale: Locale,
  workspace: string,
  id: string,
  signal: AbortSignal,
): Promise<void> {
  const csrf = await csrfToken(locale);
  if (signal.aborted) throw new DOMException("Aborted", "AbortError");
  await request(
    `${departmentProviderAssignmentsBase}/${encodeURIComponent(id)}`,
    locale,
    workspace,
    signal,
    {
      method: "DELETE",
      headers: {
        "X-CSRFToken": csrf,
      },
    },
  );
}
