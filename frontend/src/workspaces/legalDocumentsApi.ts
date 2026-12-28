import type { Locale } from "../i18n/messages";
import { csrfToken } from "../session/api";

export const DOCUMENT_VISIBILITIES = ["restricted", "case_team"] as const;
export type DocumentVisibility = (typeof DOCUMENT_VISIBILITIES)[number];

export const DOCUMENT_STATUSES = ["active", "archived"] as const;
export type DocumentStatus = (typeof DOCUMENT_STATUSES)[number];

export const DOCUMENT_GRANT_PERMISSIONS = ["read", "manage"] as const;
export type DocumentGrantPermission =
  (typeof DOCUMENT_GRANT_PERMISSIONS)[number];

export const LEGAL_DOCUMENT_MAX_BYTES = 5 * 1024 * 1024;

export const ALLOWED_DOCUMENT_TYPES: Record<string, string> = {
  ".pdf": "application/pdf",
  ".txt": "text/plain",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".docx":
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
};

export const ALLOWED_DOCUMENT_ACCEPT = Object.keys(ALLOWED_DOCUMENT_TYPES).join(
  ",",
);

export type CaseDocument = {
  id: string;
  case_id: string;
  title: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256_digest: string;
  visibility: DocumentVisibility;
  status: DocumentStatus;
  uploaded_by_account_id: string | null;
  version: number;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
};

export type CaseDocumentPage = {
  items: CaseDocument[];
  next_cursor: string | null;
};

export type CaseDocumentGrant = {
  id: string;
  document_id: string;
  account_id: string;
  permission: DocumentGrantPermission;
  granted_by_account_id: string;
  created_at: string;
};

const documentErrorCodes = [
  "validation_error",
  "authentication_required",
  "permission_denied",
  "entitlement_required",
  "not_found",
  "precondition_required",
  "precondition_failed",
  "stale_version",
  "invalid_state_transition",
  "idempotency_key_required",
  "idempotency_key_reused",
  "idempotency_in_progress",
  "payload_too_large",
  "unsupported_media_type",
  "rate_limited",
  "service_unavailable",
] as const;

export type DocumentErrorCode =
  (typeof documentErrorCodes)[number] | "transport_error";

export class LegalDocumentsApiError extends Error {
  constructor(
    public code: DocumentErrorCode,
    public status = 0,
    public retryAfter = 0,
  ) {
    super(code);
  }
}

function parseErrorCode(value: unknown): DocumentErrorCode {
  return (
    documentErrorCodes.find((candidate) => candidate === value) ??
    "transport_error"
  );
}

export function validateDocumentFile(
  file: File,
): "empty" | "too_large" | "unsupported_type" | null {
  if (file.size <= 0) return "empty";
  if (file.size > LEGAL_DOCUMENT_MAX_BYTES) return "too_large";
  const lowerName = file.name.toLowerCase();
  const dotIndex = lowerName.lastIndexOf(".");
  const ext = dotIndex >= 0 ? lowerName.slice(dotIndex) : "";
  const expectedMime = ALLOWED_DOCUMENT_TYPES[ext];
  if (!expectedMime) return "unsupported_type";
  if (file.type && file.type.toLowerCase() !== expectedMime) {
    return "unsupported_type";
  }
  return null;
}

async function documentRequest<T>(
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
      throw new LegalDocumentsApiError(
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
      error instanceof LegalDocumentsApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new LegalDocumentsApiError("transport_error");
  }
}

export async function listCaseDocuments(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  options: {
    status?: DocumentStatus;
    limit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
  } = {},
): Promise<CaseDocumentPage> {
  const params = new URLSearchParams();
  if (options.status) params.set("status", options.status);
  if (options.limit) params.set("limit", String(options.limit));
  if (options.cursor) params.set("cursor", options.cursor);
  const query = params.toString();
  const { data } = await documentRequest<{
    items?: unknown;
    next_cursor?: unknown;
  }>(
    `/v1/cases/${encodeURIComponent(caseId)}/documents${query ? `?${query}` : ""}`,
    locale,
    workspaceId,
    { signal: options.signal },
  );
  return {
    items: Array.isArray(data?.items) ? (data.items as CaseDocument[]) : [],
    next_cursor:
      typeof data?.next_cursor === "string" ? data.next_cursor : null,
  };
}

export async function getCaseDocument(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  docId: string,
  signal?: AbortSignal,
): Promise<{ document: CaseDocument; etag: string }> {
  const { data, etag } = await documentRequest<CaseDocument>(
    `/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}`,
    locale,
    workspaceId,
    { signal },
  );
  return {
    document: data,
    etag: etag ?? `"${data.version}"`,
  };
}

/**
 * Upload a private case document using FormData (multipart/form-data).
 * Intentionally omits any manual Content-Type header so the browser sets the boundary.
 */
export async function uploadCaseDocument(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  payload: {
    file: File;
    title: string;
    visibility: DocumentVisibility;
  },
  options: { idempotencyKey?: string; signal?: AbortSignal } = {},
): Promise<{ document: CaseDocument; etag: string; replayed: boolean }> {
  const csrf = await csrfToken(locale);
  const formData = new FormData();
  formData.append("file", payload.file);
  formData.append("title", payload.title);
  formData.append("visibility", payload.visibility);
  const { data, etag, replayed } = await documentRequest<CaseDocument>(
    `/v1/cases/${encodeURIComponent(caseId)}/documents`,
    locale,
    workspaceId,
    {
      method: "POST",
      headers: {
        "X-CSRFToken": csrf,
        ...(options.idempotencyKey
          ? { "Idempotency-Key": options.idempotencyKey }
          : {}),
      },
      body: formData,
      signal: options.signal,
    },
  );
  return {
    document: data,
    etag: etag ?? `"${data.version}"`,
    replayed,
  };
}

export async function updateCaseDocument(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  docId: string,
  payload: { title?: string; visibility?: DocumentVisibility },
  etag: string,
  signal?: AbortSignal,
): Promise<{ document: CaseDocument; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag: nextEtag } = await documentRequest<CaseDocument>(
    `/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}`,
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
    document: data,
    etag: nextEtag ?? `"${data.version}"`,
  };
}

/**
 * Archive a private case document.
 * Sends an empty POST with NO Content-Type header or request body per contract.
 */
export async function archiveCaseDocument(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  docId: string,
  etag: string,
  signal?: AbortSignal,
): Promise<{ document: CaseDocument; etag: string }> {
  const csrf = await csrfToken(locale);
  const { data, etag: nextEtag } = await documentRequest<CaseDocument>(
    `/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}/archive`,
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
    document: data,
    etag: nextEtag ?? `"${data.version}"`,
  };
}

export async function downloadCaseDocument(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  docId: string,
  signal?: AbortSignal,
): Promise<Blob> {
  try {
    const response = await fetch(
      `/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}/download`,
      {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
        headers: {
          "Accept-Language": locale,
          "Modora-Workspace": workspaceId,
        },
        signal,
      },
    );
    if (!response.ok) {
      let code: DocumentErrorCode = "transport_error";
      try {
        const problem = (await response.json()) as { code?: unknown };
        code = parseErrorCode(problem.code);
      } catch {
        code = "transport_error";
      }
      throw new LegalDocumentsApiError(
        code,
        response.status,
        Math.max(0, Number(response.headers.get("Retry-After")) || 0),
      );
    }
    return await response.blob();
  } catch (error) {
    if (
      error instanceof LegalDocumentsApiError ||
      (error instanceof DOMException && error.name === "AbortError")
    ) {
      throw error;
    }
    throw new LegalDocumentsApiError("transport_error");
  }
}

export async function listDocumentGrants(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  docId: string,
  signal?: AbortSignal,
): Promise<CaseDocumentGrant[]> {
  const { data } = await documentRequest<{ items?: unknown }>(
    `/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}/grants`,
    locale,
    workspaceId,
    { signal },
  );
  return Array.isArray(data?.items) ? (data.items as CaseDocumentGrant[]) : [];
}

export async function grantDocumentAccess(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  docId: string,
  payload: { account_id: string; permission: DocumentGrantPermission },
  signal?: AbortSignal,
): Promise<CaseDocumentGrant> {
  const csrf = await csrfToken(locale);
  const { data } = await documentRequest<CaseDocumentGrant>(
    `/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}/grants`,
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
  return data;
}

export async function revokeDocumentAccess(
  locale: Locale,
  workspaceId: string,
  caseId: string,
  docId: string,
  grantId: string,
  signal?: AbortSignal,
): Promise<void> {
  const csrf = await csrfToken(locale);
  await documentRequest<null>(
    `/v1/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(docId)}/grants/${encodeURIComponent(grantId)}`,
    locale,
    workspaceId,
    {
      method: "DELETE",
      headers: {
        "X-CSRFToken": csrf,
      },
      signal,
    },
  );
}
