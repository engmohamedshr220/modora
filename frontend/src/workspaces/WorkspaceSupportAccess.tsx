import { useEffect, useState, type FormEvent } from "react";
import type { Locale } from "../i18n/messages";
import {
  inspectWorkspaceSupport,
  listWorkspaceAuditEntries,
  SupportAccessError,
  type AuditAction,
  type InspectionScope,
  type SupportInspectionResult,
  type WorkspaceAuditPage,
} from "./supportAccessApi";

type Copy = {
  heading: string;
  description: string;
  actionFilterLabel: string;
  allActions: string;
  actions: Record<string, string>;
  loading: string;
  empty: string;
  unauthorized: string;
  unavailable: string;
  retry: string;
  previous: string;
  next: string;
  occurredAt: string;
  actionLabel: string;
  changesLabel: string;
  requestIdLabel: string;
  inspectHeading: string;
  scopeLabel: string;
  reasonLabel: string;
  reasonPlaceholder: string;
  reasonRequired: string;
  inspectSubmit: string;
  inspecting: string;
  inspectRecorded: string;
  scopes: Record<InspectionScope, string>;
};

const copyByLocale: Record<Locale, Copy> = {
  en: {
    heading: "Audit History & Support Access",
    description:
      "Review redacted administrative events and record every read-only support inspection.",
    actionFilterLabel: "Filter by action",
    allActions: "All actions",
    actions: {
      "workspace.created": "Workspace created",
      "workspace.settings_updated": "Settings updated",
      "workspace.support_inspected": "Support inspected",
    },
    loading: "Loading audit history…",
    empty: "No audit entries found for this filter.",
    unauthorized:
      "You do not have permission to view this workspace's audit history.",
    unavailable: "Could not load audit history. Please try again.",
    retry: "Retry",
    previous: "First page",
    next: "Next page",
    occurredAt: "Occurred at",
    actionLabel: "Action",
    changesLabel: "Redacted details",
    requestIdLabel: "Request ID",
    inspectHeading: "Run audited read-only inspection",
    scopeLabel: "Scope",
    reasonLabel: "Inspection reason",
    reasonPlaceholder:
      "Describe why this read-only check is required (min 8 chars)",
    reasonRequired: "Enter a reason between 8 and 500 characters.",
    inspectSubmit: "Inspect & record audit entry",
    inspecting: "Inspecting…",
    inspectRecorded: "Inspection recorded with audit entry",
    scopes: {
      workspace_settings: "Workspace settings",
      entitlements: "Module entitlements",
      audit_history: "Audit history summary",
      onboarding_status: "Onboarding status",
    },
  },
  ar: {
    heading: "سجل التدقيق والوصول للدعم",
    description:
      "راجع الأحداث الإدارية المنقحة وسجّل كل عملية فحص دعم للقراءة فقط.",
    actionFilterLabel: "تصفية حسب الإجراء",
    allActions: "كل الإجراءات",
    actions: {
      "workspace.created": "إنشاء مساحة العمل",
      "workspace.settings_updated": "تحديث الإعدادات",
      "workspace.support_inspected": "فحص دعم مسجّل",
    },
    loading: "جارٍ تحميل سجل التدقيق…",
    empty: "لا توجد سجلات تدقيق مطابقة للتصفية.",
    unauthorized: "ليس لديك صلاحية لعرض سجل تدقيق مساحة العمل هذه.",
    unavailable: "تعذر تحميل سجل التدقيق. يرجى المحاولة مرة أخرى.",
    retry: "إعادة المحاولة",
    previous: "الصفحة الأولى",
    next: "الصفحة التالية",
    occurredAt: "وقت الحدث",
    actionLabel: "الإجراء",
    changesLabel: "التفاصيل المنقحة",
    requestIdLabel: "معرّف الطلب",
    inspectHeading: "تشغيل فحص دعم مسجّل للقراءة فقط",
    scopeLabel: "النطاق",
    reasonLabel: "سبب الفحص",
    reasonPlaceholder: "اذكر سبب الحاجة لهذا الفحص (8 أحرف على الأقل)",
    reasonRequired: "أدخل سبباً بين 8 و500 حرف.",
    inspectSubmit: "فحص وتسجيل سجل التدقيق",
    inspecting: "جارٍ الفحص…",
    inspectRecorded: "تم تسجيل الفحص في سجل التدقيق",
    scopes: {
      workspace_settings: "إعدادات مساحة العمل",
      entitlements: "صلاحيات الوحدات",
      audit_history: "ملخص سجل التدقيق",
      onboarding_status: "حالة الإعداد الأولي",
    },
  },
};

function formatRedactedDetails(value: unknown): string {
  if (Array.isArray(value)) {
    return value.length === 0 ? "—" : value.map(String).join(", ");
  }
  if (value && typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${k}: ${String(v)}`)
      .join(" · ");
  }
  return value === null || value === undefined ? "—" : String(value);
}

export function WorkspaceSupportAccess({
  locale,
  workspace,
  csrfToken,
}: {
  locale: Locale;
  workspace: string;
  csrfToken?: string;
}) {
  const copy = copyByLocale[locale];
  const [actionFilter, setActionFilter] = useState<AuditAction | "">("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const requestKey = `${locale}:${workspace}:${actionFilter}:${cursor ?? ""}:${reloadTick}`;
  const [fetchState, setFetchState] = useState<{
    key: string;
    page: WorkspaceAuditPage | null;
    errorKind: "none" | "unauthorized" | "unavailable";
  }>({ key: "", page: null, errorKind: "none" });
  const loading = fetchState.key !== requestKey;
  const page = fetchState.page;
  const errorKind = loading ? "none" : fetchState.errorKind;

  const [scope, setScope] = useState<InspectionScope>("workspace_settings");
  const [reason, setReason] = useState("");
  const [inspectError, setInspectError] = useState<string | null>(null);
  const [inspecting, setInspecting] = useState(false);
  const [lastInspection, setLastInspection] =
    useState<SupportInspectionResult | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    listWorkspaceAuditEntries(
      locale,
      workspace,
      { action: actionFilter, limit: 25, cursor },
      controller.signal,
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        setFetchState({ key: requestKey, page: result, errorKind: "none" });
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        const nextErrorKind =
          caught instanceof SupportAccessError &&
          (caught.code === "authentication_required" ||
            caught.code === "permission_denied" ||
            caught.status === 401 ||
            caught.status === 403)
            ? "unauthorized"
            : "unavailable";
        setFetchState({
          key: requestKey,
          page: null,
          errorKind: nextErrorKind,
        });
      });
    return () => controller.abort();
  }, [locale, workspace, actionFilter, cursor, reloadTick, requestKey]);

  async function handleInspect(event: FormEvent) {
    event.preventDefault();
    const trimmed = reason.trim();
    if (trimmed.length < 8 || trimmed.length > 500) {
      setInspectError(copy.reasonRequired);
      return;
    }
    setInspectError(null);
    setInspecting(true);
    try {
      const result = await inspectWorkspaceSupport(
        locale,
        workspace,
        csrfToken ?? "",
        { scope, reason: trimmed },
      );
      setLastInspection(result);
      setReason("");
      setCursor(null);
      setReloadTick((t) => t + 1);
    } catch (caught: unknown) {
      if (
        caught instanceof SupportAccessError &&
        (caught.code === "permission_denied" ||
          caught.code === "authentication_required")
      ) {
        setFetchState((current) => ({
          ...current,
          errorKind: "unauthorized",
        }));
      } else {
        setInspectError(copy.unavailable);
      }
    } finally {
      setInspecting(false);
    }
  }

  return (
    <section
      data-testid="workspace-support-access"
      dir={locale === "ar" ? "rtl" : "ltr"}
    >
      <h2>{copy.heading}</h2>
      <p>{copy.description}</p>

      <div>
        <label htmlFor="audit-action-filter">{copy.actionFilterLabel}</label>
        <select
          id="audit-action-filter"
          data-testid="audit-action-filter"
          value={actionFilter}
          onChange={(event) => {
            setActionFilter(event.target.value as AuditAction | "");
            setCursor(null);
          }}
        >
          <option value="">{copy.allActions}</option>
          <option value="workspace.created">
            {copy.actions["workspace.created"]}
          </option>
          <option value="workspace.settings_updated">
            {copy.actions["workspace.settings_updated"]}
          </option>
          <option value="workspace.support_inspected">
            {copy.actions["workspace.support_inspected"]}
          </option>
        </select>
      </div>

      {loading && <p role="status">{copy.loading}</p>}

      {!loading && errorKind === "unauthorized" && (
        <p role="alert" data-testid="audit-unauthorized">
          {copy.unauthorized}
        </p>
      )}

      {!loading && errorKind === "unavailable" && (
        <div role="alert" data-testid="audit-unavailable">
          <p>{copy.unavailable}</p>
          <button type="button" onClick={() => setReloadTick((t) => t + 1)}>
            {copy.retry}
          </button>
        </div>
      )}

      {!loading &&
        errorKind === "none" &&
        page &&
        (page.results.length === 0 ? (
          <p role="status" data-testid="audit-empty">
            {copy.empty}
          </p>
        ) : (
          <>
            <ul data-testid="audit-entry-list">
              {page.results.map((entry) => (
                <li key={entry.id} data-testid={`audit-entry-${entry.id}`}>
                  <div>
                    <strong>
                      {copy.actions[entry.action] ?? entry.action}
                    </strong>{" "}
                    · {copy.occurredAt}:{" "}
                    <time dateTime={entry.occurred_at} dir="ltr">
                      {entry.occurred_at}
                    </time>
                  </div>
                  <div>
                    {copy.changesLabel}:{" "}
                    <bdi dir="ltr">
                      {formatRedactedDetails(entry.changed_fields)}
                    </bdi>
                  </div>
                  {entry.request_id && (
                    <div>
                      {copy.requestIdLabel}:{" "}
                      <bdi dir="ltr">{entry.request_id}</bdi>
                    </div>
                  )}
                </li>
              ))}
            </ul>
            <div>
              {cursor && (
                <button type="button" onClick={() => setCursor(null)}>
                  {copy.previous}
                </button>
              )}
              {page.has_more && page.next_cursor && (
                <button
                  type="button"
                  data-testid="audit-next-page"
                  onClick={() => setCursor(page.next_cursor)}
                >
                  {copy.next}
                </button>
              )}
            </div>
          </>
        ))}

      {errorKind !== "unauthorized" && csrfToken !== undefined && (
        <form onSubmit={handleInspect} data-testid="support-inspect-form">
          <h3>{copy.inspectHeading}</h3>
          <div>
            <label htmlFor="support-inspect-scope">{copy.scopeLabel}</label>
            <select
              id="support-inspect-scope"
              value={scope}
              onChange={(event) =>
                setScope(event.target.value as InspectionScope)
              }
            >
              <option value="workspace_settings">
                {copy.scopes.workspace_settings}
              </option>
              <option value="entitlements">{copy.scopes.entitlements}</option>
              <option value="audit_history">{copy.scopes.audit_history}</option>
              <option value="onboarding_status">
                {copy.scopes.onboarding_status}
              </option>
            </select>
          </div>
          <div>
            <label htmlFor="support-inspect-reason">{copy.reasonLabel}</label>
            <textarea
              id="support-inspect-reason"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
              placeholder={copy.reasonPlaceholder}
              maxLength={500}
            />
          </div>
          {inspectError && <p role="alert">{inspectError}</p>}
          <button type="submit" disabled={inspecting}>
            {inspecting ? copy.inspecting : copy.inspectSubmit}
          </button>
          {lastInspection && (
            <p role="status" data-testid="support-inspect-confirmation">
              {copy.inspectRecorded}:{" "}
              <bdi dir="ltr">{lastInspection.audit_entry_id}</bdi>
            </p>
          )}
        </form>
      )}
    </section>
  );
}
