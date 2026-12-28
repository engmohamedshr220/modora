import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  organizationMessages,
  resourceMessages,
  type Locale,
} from "../i18n/messages";
import { listLocations, type LocationRecord } from "./catalogApi";
import {
  listBranches,
  listDepartments,
  orgLocalizedLabel,
  type BranchRecord,
  type DepartmentRecord,
} from "./organizationApi";
import {
  activateResource,
  archiveResource,
  createResource,
  deactivateResource,
  getResource,
  listResources,
  RESOURCE_STATUSES,
  RESOURCE_TYPES,
  ResourceApiError,
  resourceLocalizedLabel,
  updateResource,
  type BookableResourceCreatePayload,
  type BookableResourceRecord,
  type ResourceLocalizedText,
  type ResourceStatus,
  type ResourceType,
} from "./resourceApi";
import { extractCursorParam } from "./staffApi";

type FieldName =
  | "location_id"
  | "name.en"
  | "name.ar"
  | "code"
  | "resource_type"
  | "description.en"
  | "description.ar"
  | "branch_id"
  | "department_id";

const CODE_REGEX = /^[a-z0-9][a-z0-9_-]{0,31}$/;

function futureTimestamp(seconds: number): number {
  return Date.now() + seconds * 1000;
}

function buildLocalizedPayload(en: string, ar: string): ResourceLocalizedText {
  const result: ResourceLocalizedText = {};
  const trimmedEn = en.trim();
  const trimmedAr = ar.trim();
  if (trimmedEn) result.en = trimmedEn;
  if (trimmedAr) result.ar = trimmedAr;
  return result;
}

export function WorkspaceResources({
  locale,
  workspace,
  canWrite,
}: {
  locale: Locale;
  workspace: string;
  canWrite: boolean;
}) {
  const copy = resourceMessages[locale];
  const orgCopy = organizationMessages[locale];

  const [locations, setLocations] = useState<LocationRecord[]>([]);
  const [branches, setBranches] = useState<BranchRecord[]>([]);
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);

  const [resources, setResources] = useState<BookableResourceRecord[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [prevCursor, setPrevCursor] = useState<string | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const [filterLocationId, setFilterLocationId] = useState("");
  const [filterType, setFilterType] = useState<"" | ResourceType>("");
  const [filterStatus, setFilterStatus] = useState<"" | ResourceStatus>("");

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [loadError, setLoadError] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingEtag, setEditingEtag] = useState<string | null>(null);
  const [locationId, setLocationId] = useState("");
  const [nameEn, setNameEn] = useState("");
  const [nameAr, setNameAr] = useState("");
  const [code, setCode] = useState("");
  const [resourceType, setResourceType] = useState<ResourceType>("room");
  const [descriptionEn, setDescriptionEn] = useState("");
  const [descriptionAr, setDescriptionAr] = useState("");
  const [branchId, setBranchId] = useState("");
  const [departmentId, setDepartmentId] = useState("");

  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<
    "created" | "saved" | "activated" | "deactivated" | "archived" | null
  >(null);
  const [staleConflict, setStaleConflict] = useState(false);
  const [submitError, setSubmitError] = useState<
    | "validation"
    | "conflict"
    | "invalid_transition"
    | "limited"
    | "unavailable"
    | null
  >(null);
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<FieldName, string>>
  >({});

  const [archiveTarget, setArchiveTarget] =
    useState<BookableResourceRecord | null>(null);
  const archiveDialogRef = useRef<HTMLDialogElement>(null);
  const archiveKeyRef = useRef("");
  const createKeyRef = useRef<string | null>(null);
  const updateKeyRef = useRef<string | null>(null);
  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const nameEnInput = useRef<HTMLInputElement>(null);
  const nameArInput = useRef<HTMLInputElement>(null);

  const notifyAuthorityLost = useCallback(() => {
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, []);

  const resetForm = useCallback(() => {
    setEditingId(null);
    setEditingEtag(null);
    setLocationId("");
    setNameEn("");
    setNameAr("");
    setCode("");
    setResourceType("room");
    setDescriptionEn("");
    setDescriptionAr("");
    setBranchId("");
    setDepartmentId("");
    setFieldErrors({});
    setStaleConflict(false);
    setSubmitError(null);
    createKeyRef.current = null;
    updateKeyRef.current = null;
  }, []);

  const applyRecordToForm = useCallback(
    (record: BookableResourceRecord, etag: string) => {
      setEditingId(record.id);
      setEditingEtag(etag);
      setLocationId(record.location_id);
      setNameEn(record.name.en ?? "");
      setNameAr(record.name.ar ?? "");
      setCode(record.code);
      setResourceType(record.resource_type);
      setDescriptionEn(record.description?.en ?? "");
      setDescriptionAr(record.description?.ar ?? "");
      setBranchId(record.branch_id ?? "");
      setDepartmentId(record.department_id ?? "");
      setFieldErrors({});
      setStaleConflict(false);
      setSubmitError(null);
      setNotice(null);
      createKeyRef.current = null;
      updateKeyRef.current = null;
    },
    [],
  );

  // Load supporting locations/branches/departments (owner needs them for forms & labels;
  // staff can defensively benefit from labels if available, otherwise fall back gracefully).
  useEffect(() => {
    if (!canWrite) return;
    const controller = new AbortController();
    void listLocations(locale, workspace, { isActive: true }, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setLocations(res.results.filter((loc) => loc.is_active));
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setLocations([]);
      });
    void listBranches(locale, workspace, {
      status: "active",
      limit: 100,
      signal: controller.signal,
    })
      .then((res) => {
        if (!controller.signal.aborted) setBranches(res.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setBranches([]);
      });
    void listDepartments(locale, workspace, {
      status: "active",
      limit: 100,
      signal: controller.signal,
    })
      .then((res) => {
        if (!controller.signal.aborted) setDepartments(res.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setDepartments([]);
      });
    return () => controller.abort();
  }, [locale, workspace, canWrite, revision]);

  // Load resources page.
  useEffect(() => {
    const controller = new AbortController();
    void listResources(locale, workspace, {
      locationId: filterLocationId || undefined,
      resourceType: filterType || undefined,
      status: filterStatus || undefined,
      cursor,
      limit: 25,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted) return;
        setResources(page.results);
        setNextCursor(extractCursorParam(page.next));
        setPrevCursor(extractCursorParam(page.previous));
        setEntitlementDisabled(false);
        setLoadError(false);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (error instanceof ResourceApiError) {
          if (
            error.status === 401 ||
            error.code === "authentication_required" ||
            error.status === 404 ||
            error.code === "not_found"
          ) {
            notifyAuthorityLost();
            return;
          }
          if (error.status === 403 && error.code === "entitlement_required") {
            setEntitlementDisabled(true);
            setLoadError(false);
            setLoading(false);
            return;
          }
        }
        setLoadError(true);
        setLoading(false);
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    filterLocationId,
    filterType,
    filterStatus,
    cursor,
    revision,
    notifyAuthorityLost,
  ]);

  useEffect(() => {
    const abortAll = () => {
      generation.current += 1;
      pending.current?.abort();
    };
    window.addEventListener("pagehide", abortAll);
    window.addEventListener("workspace-authority-lost", abortAll);
    return () => {
      abortAll();
      window.removeEventListener("pagehide", abortAll);
      window.removeEventListener("workspace-authority-lost", abortAll);
    };
  }, []);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(
      () => setDeadline(0),
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [deadline]);

  function clearFieldError(field: FieldName) {
    setFieldErrors((prev) => {
      if (!(field in prev)) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });
    setNotice(null);
    setSubmitError(null);
  }

  function triggerReloadList() {
    setLoading(true);
    setLoadError(false);
    setEntitlementDisabled(false);
    setRevision((value) => value + 1);
  }

  function handleLocationChange(nextLocationId: string) {
    setLocationId(nextLocationId);
    clearFieldError("location_id");
    clearFieldError("branch_id");
    clearFieldError("department_id");
    const loc = locations.find((item) => item.id === nextLocationId);
    if (loc) {
      setBranchId(loc.branch_id ?? "");
      setDepartmentId(loc.department_id ?? "");
    } else {
      setBranchId("");
      setDepartmentId("");
    }
  }

  function handleApiError(error: unknown) {
    if (error instanceof ResourceApiError) {
      if (
        error.status === 401 ||
        error.code === "authentication_required" ||
        error.status === 404 ||
        error.code === "not_found"
      ) {
        notifyAuthorityLost();
        return;
      }
      if (error.status === 403 && error.code === "entitlement_required") {
        setEntitlementDisabled(true);
        return;
      }
      if (
        error.code === "precondition_failed" ||
        error.code === "precondition_required"
      ) {
        setStaleConflict(true);
        updateKeyRef.current = null;
        return;
      }
      if (error.code === "conflict") {
        setSubmitError("conflict");
        createKeyRef.current = null;
        updateKeyRef.current = null;
        return;
      }
      if (error.code === "invalid_state_transition") {
        setSubmitError("invalid_transition");
        updateKeyRef.current = null;
        return;
      }
      if (error.code === "validation_error") {
        const mapped: Partial<Record<FieldName, string>> = {};
        for (const item of error.errors) {
          if (item.field === "name") {
            mapped["name.en"] = item.message || copy.invalidName;
            mapped["name.ar"] = item.message || copy.invalidName;
          } else if (item.field === "description") {
            mapped["description.en"] = item.message || copy.validationSummary;
            mapped["description.ar"] = item.message || copy.validationSummary;
          } else if (
            item.field === "location_id" ||
            item.field === "name.en" ||
            item.field === "name.ar" ||
            item.field === "code" ||
            item.field === "resource_type" ||
            item.field === "description.en" ||
            item.field === "description.ar" ||
            item.field === "branch_id" ||
            item.field === "department_id"
          ) {
            mapped[item.field] = item.message || copy.validationSummary;
          }
        }
        setFieldErrors(mapped);
        setSubmitError("validation");
        createKeyRef.current = null;
        updateKeyRef.current = null;
        return;
      }
      if (error.code === "idempotency_key_reused") {
        createKeyRef.current = null;
        updateKeyRef.current = null;
        setSubmitError("unavailable");
        return;
      }
      if (error.code === "rate_limited") {
        setSubmitError("limited");
        if (error.retryAfter > 0) {
          setDeadline(futureTimestamp(error.retryAfter));
        }
        return;
      }
    }
    setSubmitError("unavailable");
  }

  async function startEdit(id: string) {
    if (busy) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setSubmitError(null);
    setNotice(null);
    try {
      const snapshot = await getResource(
        locale,
        workspace,
        id,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applyRecordToForm(snapshot.resource, snapshot.etag);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      handleApiError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!canWrite || busy || deadline) return;

    setNotice(null);
    setStaleConflict(false);
    setSubmitError(null);

    const namePayload = buildLocalizedPayload(nameEn, nameAr);
    const normalizedCode = code.trim().toLowerCase();
    const localErrors: Partial<Record<FieldName, string>> = {};
    if (!locationId) {
      localErrors.location_id = copy.invalidLocation;
    }
    if (Object.keys(namePayload).length === 0) {
      localErrors["name.en"] = copy.invalidName;
      localErrors["name.ar"] = copy.invalidName;
    }
    if (!CODE_REGEX.test(normalizedCode)) {
      localErrors.code = copy.invalidCode;
    }
    if (Object.keys(localErrors).length > 0) {
      setFieldErrors(localErrors);
      setSubmitError("validation");
      if (localErrors["name.en"] || localErrors["name.ar"]) {
        if (locale === "ar") nameArInput.current?.focus();
        else nameEnInput.current?.focus();
      }
      return;
    }

    const descriptionPayload = buildLocalizedPayload(
      descriptionEn,
      descriptionAr,
    );
    const selectedLocation = locations.find((item) => item.id === locationId);
    const resolvedBranchId = branchId || null;
    const resolvedDeptId = branchId ? departmentId || null : null;

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setFieldErrors({});

    try {
      if (editingId && editingEtag) {
        const key = updateKeyRef.current ?? crypto.randomUUID();
        updateKeyRef.current = key;
        await updateResource(
          locale,
          workspace,
          editingId,
          {
            location_id: locationId,
            name: namePayload,
            code: normalizedCode,
            resource_type: resourceType,
            description: descriptionPayload,
            branch_id: resolvedBranchId,
            department_id: resolvedDeptId,
          },
          editingEtag,
          key,
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetForm();
        setNotice("saved");
      } else {
        const key = createKeyRef.current ?? crypto.randomUUID();
        createKeyRef.current = key;
        const payload: BookableResourceCreatePayload = {
          location_id: locationId,
          name: namePayload,
          code: normalizedCode,
          resource_type: resourceType,
          ...(Object.keys(descriptionPayload).length > 0
            ? { description: descriptionPayload }
            : {}),
          ...(resolvedBranchId !== (selectedLocation?.branch_id ?? null)
            ? { branch_id: resolvedBranchId }
            : resolvedBranchId
              ? { branch_id: resolvedBranchId }
              : {}),
          ...(resolvedDeptId !== (selectedLocation?.department_id ?? null)
            ? { department_id: resolvedDeptId }
            : resolvedDeptId
              ? { department_id: resolvedDeptId }
              : {}),
        };
        await createResource(
          locale,
          workspace,
          payload,
          key,
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetForm();
        setNotice("created");
      }
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      handleApiError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  async function runTransition(
    item: BookableResourceRecord,
    action: "activate" | "deactivate",
  ) {
    if (!canWrite || busy || deadline) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setNotice(null);
    setSubmitError(null);
    setStaleConflict(false);
    try {
      const fn = action === "activate" ? activateResource : deactivateResource;
      await fn(
        locale,
        workspace,
        item.id,
        crypto.randomUUID(),
        `"v${item.version}"`,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      setNotice(action === "activate" ? "activated" : "deactivated");
      if (editingId === item.id) resetForm();
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      handleApiError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  function openArchiveDialog(item: BookableResourceRecord) {
    setArchiveTarget(item);
    archiveKeyRef.current = crypto.randomUUID();
    setNotice(null);
    setSubmitError(null);
    setStaleConflict(false);
    archiveDialogRef.current?.showModal();
  }

  function closeArchiveDialog() {
    archiveDialogRef.current?.close();
    setArchiveTarget(null);
  }

  async function confirmArchive() {
    if (!archiveTarget || busy) return;
    const target = archiveTarget;
    const key = archiveKeyRef.current || crypto.randomUUID();
    archiveDialogRef.current?.close();
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setNotice(null);
    setSubmitError(null);
    try {
      await archiveResource(
        locale,
        workspace,
        target.id,
        key,
        `"v${target.version}"`,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      setArchiveTarget(null);
      if (editingId === target.id) resetForm();
      setNotice("archived");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      setArchiveTarget(null);
      handleApiError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  const locationLabel = (id: string) => {
    const found = locations.find((item) => item.id === id);
    return found ? resourceLocalizedLabel(found.name, locale) : id;
  };

  const scopeLabel = (item: BookableResourceRecord) => {
    if (!item.branch_id && !item.department_id) return null;
    const branch = branches.find((b) => b.id === item.branch_id);
    const dept = departments.find((d) => d.id === item.department_id);
    const bLabel = branch
      ? orgLocalizedLabel(branch.name, locale) || branch.code
      : item.branch_id;
    if (item.department_id) {
      const dLabel = dept
        ? orgLocalizedLabel(dept.name, locale) || dept.code
        : item.department_id;
      return `${bLabel ?? ""} / ${dLabel}`;
    }
    return `${orgCopy.scopeBranch}: ${bLabel}`;
  };

  const hasActiveFilters = Boolean(
    filterLocationId || filterType || filterStatus,
  );
  const selectedLocation = locations.find((item) => item.id === locationId);
  const availableDepartments = branchId
    ? departments.filter((d) => d.branch_id === branchId)
    : [];
  const lockBranchToLocation = Boolean(selectedLocation?.branch_id);
  const lockDeptToLocation = Boolean(selectedLocation?.department_id);

  return (
    <section
      className="workspace-resources"
      aria-labelledby="resources-heading"
    >
      <div className="profile-header">
        <h2 id="resources-heading" tabIndex={-1}>
          {copy.heading}
        </h2>
        {!loading && !entitlementDisabled && (
          <button
            type="button"
            disabled={loading || busy}
            onClick={triggerReloadList}
          >
            {copy.reload}
          </button>
        )}
      </div>

      {loading && <p role="status">{copy.loading}</p>}

      {!loading && entitlementDisabled && (
        <p className="profile-hint" role="status">
          {copy.entitlementDisabled}
        </p>
      )}

      {!loading && !entitlementDisabled && loadError && (
        <div className="profile-banner" role="alert">
          <p>{copy.loadFailed}</p>
          <div className="registration-actions">
            <button type="button" onClick={triggerReloadList}>
              {copy.reload}
            </button>
          </div>
        </div>
      )}

      {!loading && !entitlementDisabled && !loadError && (
        <>
          {!canWrite && <p className="profile-hint">{copy.readOnlyHint}</p>}

          <div className="registration-actions">
            {canWrite && locations.length > 0 && (
              <label>
                {copy.filterLocation}
                <select
                  value={filterLocationId}
                  onChange={(event) => {
                    setFilterLocationId(event.target.value);
                    setCursor(null);
                  }}
                >
                  <option value="">{copy.allLocations}</option>
                  {locations.map((loc) => (
                    <option key={loc.id} value={loc.id}>
                      {resourceLocalizedLabel(loc.name, locale)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label>
              {copy.filterType}
              <select
                value={filterType}
                onChange={(event) => {
                  setFilterType(event.target.value as "" | ResourceType);
                  setCursor(null);
                }}
              >
                <option value="">{copy.allTypes}</option>
                {RESOURCE_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {copy.types[type]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {copy.filterStatus}
              <select
                value={filterStatus}
                onChange={(event) => {
                  setFilterStatus(event.target.value as "" | ResourceStatus);
                  setCursor(null);
                }}
              >
                <option value="">{copy.allStatuses}</option>
                {RESOURCE_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {copy.statuses[status]}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {notice && <p role="status">{copy[notice]}</p>}
          {submitError === "conflict" && (
            <p role="alert">{copy.conflictError}</p>
          )}
          {submitError === "invalid_transition" && (
            <p role="alert">{copy.invalidTransition}</p>
          )}
          {submitError === "limited" && <p role="alert">{copy.rateLimited}</p>}
          {submitError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}

          {resources.length === 0 ? (
            <p>{hasActiveFilters ? copy.emptyFiltered : copy.empty}</p>
          ) : (
            <ul className="location-list" aria-label={copy.heading}>
              {resources.map((item) => {
                const scope = scopeLabel(item);
                const desc = resourceLocalizedLabel(item.description, locale);
                return (
                  <li key={item.id} className="location-card">
                    <div className="location-card-header">
                      <strong>
                        <bdi>{resourceLocalizedLabel(item.name, locale)}</bdi>
                      </strong>
                      <div className="location-badges">
                        <span className="location-badge">
                          <bdi dir="ltr">{item.code}</bdi>
                        </span>
                        <span className="location-badge">
                          {copy.types[item.resource_type]}
                        </span>
                        <span className="location-badge">
                          {copy.statuses[item.status]}
                        </span>
                        {scope && (
                          <span className="location-badge">
                            <bdi>{scope}</bdi>
                          </span>
                        )}
                      </div>
                    </div>
                    {canWrite && locations.length > 0 && (
                      <p className="profile-hint">
                        <bdi>{locationLabel(item.location_id)}</bdi>
                      </p>
                    )}
                    {desc && (
                      <p className="profile-hint">
                        <bdi>{desc}</bdi>
                      </p>
                    )}
                    {canWrite && item.status !== "archived" && (
                      <div className="registration-actions">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void startEdit(item.id)}
                        >
                          {copy.edit}
                        </button>
                        {item.status === "active" ? (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              void runTransition(item, "deactivate")
                            }
                          >
                            {copy.deactivate}
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void runTransition(item, "activate")}
                          >
                            {copy.activate}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => openArchiveDialog(item)}
                        >
                          {copy.archive}
                        </button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          {(prevCursor !== null || nextCursor !== null) && (
            <div className="registration-actions">
              <button
                type="button"
                disabled={loading || prevCursor === null}
                onClick={() => setCursor(prevCursor)}
              >
                {copy.previous}
              </button>
              <button
                type="button"
                disabled={loading || nextCursor === null}
                onClick={() => setCursor(nextCursor)}
              >
                {copy.next}
              </button>
            </div>
          )}

          {canWrite && (
            <>
              <h3>{editingId ? copy.editHeading : copy.createHeading}</h3>

              {staleConflict && editingId && (
                <div className="profile-banner" role="alert">
                  <p>{copy.staleConflict}</p>
                  <div className="registration-actions">
                    <button
                      type="button"
                      onClick={() => {
                        void startEdit(editingId);
                        setRevision((value) => value + 1);
                      }}
                    >
                      {copy.reloadItem}
                    </button>
                  </div>
                </div>
              )}

              {submitError === "validation" && (
                <p role="alert">{copy.validationSummary}</p>
              )}

              {locations.length === 0 && !editingId ? (
                <p className="profile-hint">{copy.noActiveLocations}</p>
              ) : (
                <form onSubmit={(event) => void handleSubmit(event)} noValidate>
                  <div>
                    <label htmlFor="resource-location">{copy.location}</label>
                    <select
                      id="resource-location"
                      value={locationId}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.location_id)}
                      aria-describedby={
                        fieldErrors.location_id
                          ? "resource-location-error"
                          : undefined
                      }
                      onChange={(event) =>
                        handleLocationChange(event.target.value)
                      }
                    >
                      <option value="">{copy.selectLocation}</option>
                      {locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {resourceLocalizedLabel(loc.name, locale)}
                        </option>
                      ))}
                    </select>
                    {fieldErrors.location_id && (
                      <p
                        id="resource-location-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.location_id}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="resource-name-en">{copy.nameEn}</label>
                    <input
                      id="resource-name-en"
                      ref={nameEnInput}
                      dir="ltr"
                      lang="en"
                      value={nameEn}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors["name.en"])}
                      aria-describedby={
                        fieldErrors["name.en"]
                          ? "resource-name-en-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setNameEn(event.target.value);
                        clearFieldError("name.en");
                        clearFieldError("name.ar");
                      }}
                    />
                    {fieldErrors["name.en"] && (
                      <p
                        id="resource-name-en-error"
                        className="profile-field-error"
                      >
                        {fieldErrors["name.en"]}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="resource-name-ar">{copy.nameAr}</label>
                    <input
                      id="resource-name-ar"
                      ref={nameArInput}
                      dir="rtl"
                      lang="ar"
                      value={nameAr}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors["name.ar"])}
                      aria-describedby={
                        fieldErrors["name.ar"]
                          ? "resource-name-ar-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setNameAr(event.target.value);
                        clearFieldError("name.ar");
                        clearFieldError("name.en");
                      }}
                    />
                    {fieldErrors["name.ar"] && (
                      <p
                        id="resource-name-ar-error"
                        className="profile-field-error"
                      >
                        {fieldErrors["name.ar"]}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="resource-code">{copy.code}</label>
                    <input
                      id="resource-code"
                      dir="ltr"
                      value={code}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.code)}
                      aria-describedby={
                        fieldErrors.code
                          ? "resource-code-error"
                          : "resource-code-hint"
                      }
                      onChange={(event) => {
                        setCode(event.target.value);
                        clearFieldError("code");
                      }}
                    />
                    <p id="resource-code-hint" className="profile-hint">
                      {copy.codeHint}
                    </p>
                    {fieldErrors.code && (
                      <p
                        id="resource-code-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.code}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="resource-type">{copy.resourceType}</label>
                    <select
                      id="resource-type"
                      value={resourceType}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.resource_type)}
                      aria-describedby={
                        fieldErrors.resource_type
                          ? "resource-type-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setResourceType(event.target.value as ResourceType);
                        clearFieldError("resource_type");
                      }}
                    >
                      {RESOURCE_TYPES.map((type) => (
                        <option key={type} value={type}>
                          {copy.types[type]}
                        </option>
                      ))}
                    </select>
                    {fieldErrors.resource_type && (
                      <p
                        id="resource-type-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.resource_type}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="resource-description-en">
                      {copy.descriptionEn}
                    </label>
                    <textarea
                      id="resource-description-en"
                      dir="ltr"
                      lang="en"
                      value={descriptionEn}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors["description.en"])}
                      aria-describedby={
                        fieldErrors["description.en"]
                          ? "resource-description-en-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setDescriptionEn(event.target.value);
                        clearFieldError("description.en");
                      }}
                    />
                    {fieldErrors["description.en"] && (
                      <p
                        id="resource-description-en-error"
                        className="profile-field-error"
                      >
                        {fieldErrors["description.en"]}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="resource-description-ar">
                      {copy.descriptionAr}
                    </label>
                    <textarea
                      id="resource-description-ar"
                      dir="rtl"
                      lang="ar"
                      value={descriptionAr}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors["description.ar"])}
                      aria-describedby={
                        fieldErrors["description.ar"]
                          ? "resource-description-ar-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setDescriptionAr(event.target.value);
                        clearFieldError("description.ar");
                      }}
                    />
                    {fieldErrors["description.ar"] && (
                      <p
                        id="resource-description-ar-error"
                        className="profile-field-error"
                      >
                        {fieldErrors["description.ar"]}
                      </p>
                    )}
                  </div>

                  {branches.length > 0 && (
                    <>
                      <div>
                        <label htmlFor="resource-branch">{copy.branch}</label>
                        <select
                          id="resource-branch"
                          value={branchId}
                          disabled={busy || lockBranchToLocation}
                          aria-invalid={Boolean(fieldErrors.branch_id)}
                          aria-describedby={
                            fieldErrors.branch_id
                              ? "resource-branch-error"
                              : undefined
                          }
                          onChange={(event) => {
                            setBranchId(event.target.value);
                            setDepartmentId("");
                            clearFieldError("branch_id");
                            clearFieldError("department_id");
                          }}
                        >
                          <option value="">{copy.inheritBranch}</option>
                          {branches.map((branch) => (
                            <option key={branch.id} value={branch.id}>
                              {orgLocalizedLabel(branch.name, locale) ||
                                branch.code}
                            </option>
                          ))}
                        </select>
                        {fieldErrors.branch_id && (
                          <p
                            id="resource-branch-error"
                            className="profile-field-error"
                          >
                            {fieldErrors.branch_id}
                          </p>
                        )}
                      </div>

                      {branchId && availableDepartments.length > 0 && (
                        <div>
                          <label htmlFor="resource-department">
                            {copy.department}
                          </label>
                          <select
                            id="resource-department"
                            value={departmentId}
                            disabled={busy || lockDeptToLocation}
                            aria-invalid={Boolean(fieldErrors.department_id)}
                            aria-describedby={
                              fieldErrors.department_id
                                ? "resource-department-error"
                                : undefined
                            }
                            onChange={(event) => {
                              setDepartmentId(event.target.value);
                              clearFieldError("department_id");
                            }}
                          >
                            <option value="">{copy.inheritDepartment}</option>
                            {availableDepartments.map((dept) => (
                              <option key={dept.id} value={dept.id}>
                                {orgLocalizedLabel(dept.name, locale) ||
                                  dept.code}
                              </option>
                            ))}
                          </select>
                          {fieldErrors.department_id && (
                            <p
                              id="resource-department-error"
                              className="profile-field-error"
                            >
                              {fieldErrors.department_id}
                            </p>
                          )}
                        </div>
                      )}
                    </>
                  )}

                  <div className="registration-actions">
                    <button type="submit" disabled={busy || Boolean(deadline)}>
                      {busy ? copy.saving : editingId ? copy.save : copy.create}
                    </button>
                    {editingId && (
                      <button type="button" disabled={busy} onClick={resetForm}>
                        {copy.cancel}
                      </button>
                    )}
                  </div>
                </form>
              )}

              <dialog
                ref={archiveDialogRef}
                aria-labelledby="resource-archive-title"
                aria-describedby="resource-archive-description"
                onCancel={() => setArchiveTarget(null)}
              >
                <h2 id="resource-archive-title">{copy.confirmArchiveTitle}</h2>
                <p id="resource-archive-description">
                  {copy.confirmArchiveBody}
                  {archiveTarget && (
                    <>
                      {" "}
                      <strong>
                        <bdi>
                          {resourceLocalizedLabel(archiveTarget.name, locale)}
                        </bdi>
                      </strong>
                    </>
                  )}
                </p>
                <div className="registration-actions">
                  <button type="button" onClick={closeArchiveDialog}>
                    {copy.cancel}
                  </button>
                  <button type="button" onClick={() => void confirmArchive()}>
                    {copy.confirmArchive}
                  </button>
                </div>
              </dialog>
            </>
          )}
        </>
      )}
    </section>
  );
}
