import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { occurrenceMessages, type Locale } from "../i18n/messages";
import {
  listLocations,
  listProviders,
  listServices,
  type LocationRecord,
  type ProviderRecord,
  type ServiceRecord,
} from "./catalogApi";
import {
  cancelOccurrence,
  closeOccurrence,
  createOccurrence,
  getOccurrence,
  listOccurrences,
  OCCURRENCE_STATUSES,
  OccurrenceApiError,
  occurrenceLocalizedLabel,
  reopenOccurrence,
  updateOccurrence,
  type OccurrenceCreatePayload,
  type OccurrenceLocalizedText,
  type OccurrencePatchPayload,
  type OccurrenceRecord,
  type OccurrenceStatus,
} from "./occurrenceApi";
import {
  listBranches,
  listDepartments,
  orgLocalizedLabel,
  type BranchRecord,
  type DepartmentRecord,
} from "./organizationApi";
import { extractCursorParam } from "./staffApi";

type FieldName =
  | "service_id"
  | "location_id"
  | "provider_id"
  | "starts_at"
  | "ends_at"
  | "total_capacity"
  | "title.en"
  | "title.ar"
  | "code"
  | "branch_id"
  | "department_id";

const CODE_REGEX = /^[a-z0-9][a-z0-9_-]{0,31}$/;
const MIN_CAPACITY = 1;
const MAX_CAPACITY = 100_000;

function futureTimestamp(seconds: number): number {
  return Date.now() + seconds * 1000;
}

function buildLocalizedPayload(
  en: string,
  ar: string,
): OccurrenceLocalizedText {
  const result: OccurrenceLocalizedText = {};
  const trimmedEn = en.trim();
  const trimmedAr = ar.trim();
  if (trimmedEn) result.en = trimmedEn;
  if (trimmedAr) result.ar = trimmedAr;
  return result;
}

function tzOffsetMs(utcMs: number, timeZone: string): number {
  const formatter = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hour12: false,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  const parts = formatter.formatToParts(new Date(utcMs));
  const map: Record<string, number> = {};
  for (const part of parts) {
    if (part.type !== "literal") map[part.type] = Number(part.value);
  }
  const hour = map.hour === 24 ? 0 : map.hour;
  const asUtc = Date.UTC(
    map.year,
    map.month - 1,
    map.day,
    hour,
    map.minute,
    map.second,
  );
  return asUtc - utcMs;
}

function toRfc3339NoFraction(
  localInput: string,
  timeZone?: string | null,
): string | null {
  const trimmed = localInput.trim();
  const match = trimmed.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  if (!match) return null;
  const [, y, m, d, hh, mm] = match;
  if (!timeZone) {
    const parsed = new Date(trimmed);
    if (Number.isNaN(parsed.getTime())) return null;
    return parsed.toISOString().replace(/\.\d{3}Z$/, "Z");
  }
  try {
    const naiveUtcMs = Date.UTC(
      Number(y),
      Number(m) - 1,
      Number(d),
      Number(hh),
      Number(mm),
      0,
    );
    const firstOffset = tzOffsetMs(naiveUtcMs, timeZone);
    const firstGuess = naiveUtcMs - firstOffset;
    const secondOffset = tzOffsetMs(firstGuess, timeZone);
    const finalMs = naiveUtcMs - secondOffset;
    return new Date(finalMs).toISOString().replace(/\.\d{3}Z$/, "Z");
  } catch {
    return null;
  }
}

function toDateTimeLocalValue(iso: string): string {
  if (!iso) return "";
  return iso.length >= 16 ? iso.slice(0, 16) : iso;
}

function formatDisplayInstant(iso: string): string {
  if (!iso) return "";
  const match = iso.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/);
  return match ? `${match[1]} ${match[2]}` : iso;
}

export function WorkspaceOccurrences({
  locale,
  workspace,
  canWrite,
}: {
  locale: Locale;
  workspace: string;
  canWrite: boolean;
}) {
  const copy = occurrenceMessages[locale];

  const [services, setServices] = useState<ServiceRecord[]>([]);
  const [locations, setLocations] = useState<LocationRecord[]>([]);
  const [providers, setProviders] = useState<ProviderRecord[]>([]);
  const [branches, setBranches] = useState<BranchRecord[]>([]);
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);

  const [occurrences, setOccurrences] = useState<OccurrenceRecord[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [prevCursor, setPrevCursor] = useState<string | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const [filterServiceId, setFilterServiceId] = useState("");
  const [filterLocationId, setFilterLocationId] = useState("");
  const [filterStatus, setFilterStatus] = useState<"" | OccurrenceStatus>("");

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [loadError, setLoadError] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingEtag, setEditingEtag] = useState<string | null>(null);
  const [serviceId, setServiceId] = useState("");
  const [locationId, setLocationId] = useState("");
  const [providerId, setProviderId] = useState("");
  const [startsAt, setStartsAt] = useState("");
  const [endsAt, setEndsAt] = useState("");
  const [totalCapacity, setTotalCapacity] = useState("10");
  const [titleEn, setTitleEn] = useState("");
  const [titleAr, setTitleAr] = useState("");
  const [code, setCode] = useState("");
  const [isPublic, setIsPublic] = useState(true);
  const [branchId, setBranchId] = useState("");
  const [departmentId, setDepartmentId] = useState("");

  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<
    "created" | "saved" | "closed" | "reopened" | "cancelled" | null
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

  const [cancelTarget, setCancelTarget] = useState<OccurrenceRecord | null>(
    null,
  );
  const cancelDialogRef = useRef<HTMLDialogElement>(null);
  const cancelKeyRef = useRef("");
  const createKeyRef = useRef<string | null>(null);
  const updateKeyRef = useRef<string | null>(null);
  const initialStartsAtRef = useRef("");
  const initialEndsAtRef = useRef("");
  const editingTimeZoneRef = useRef<string | null>(null);
  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const serviceSelectRef = useRef<HTMLSelectElement>(null);
  const capacityInputRef = useRef<HTMLInputElement>(null);

  const notifyAuthorityLost = useCallback(() => {
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, []);

  const resetForm = useCallback(() => {
    setEditingId(null);
    setEditingEtag(null);
    setServiceId("");
    setLocationId("");
    setProviderId("");
    setStartsAt("");
    setEndsAt("");
    setTotalCapacity("10");
    setTitleEn("");
    setTitleAr("");
    setCode("");
    setIsPublic(true);
    setBranchId("");
    setDepartmentId("");
    setFieldErrors({});
    setStaleConflict(false);
    setSubmitError(null);
    createKeyRef.current = null;
    updateKeyRef.current = null;
    initialStartsAtRef.current = "";
    initialEndsAtRef.current = "";
    editingTimeZoneRef.current = null;
  }, []);

  const applyRecordToForm = useCallback(
    (record: OccurrenceRecord, etag: string) => {
      const nextStarts = toDateTimeLocalValue(
        record.local_starts_at || record.starts_at,
      );
      const nextEnds = toDateTimeLocalValue(
        record.local_ends_at || record.ends_at,
      );
      setEditingId(record.id);
      setEditingEtag(etag);
      setServiceId(record.service_id);
      setLocationId(record.location_id);
      setProviderId(record.provider_id ?? "");
      setStartsAt(nextStarts);
      setEndsAt(nextEnds);
      initialStartsAtRef.current = nextStarts;
      initialEndsAtRef.current = nextEnds;
      editingTimeZoneRef.current = record.time_zone;
      setTotalCapacity(String(record.total_capacity));
      setTitleEn(record.title?.en ?? "");
      setTitleAr(record.title?.ar ?? "");
      setCode(record.code ?? "");
      setIsPublic(record.is_public);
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

  // Load supporting catalog & org selectors for owner write forms.
  useEffect(() => {
    if (!canWrite) return;
    const controller = new AbortController();
    void listServices(
      locale,
      workspace,
      { bookingModel: "capacity", isActive: true },
      controller.signal,
    )
      .then((res) => {
        if (!controller.signal.aborted) {
          setServices(
            res.results.filter(
              (svc) => svc.is_active && svc.booking_model === "capacity",
            ),
          );
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setServices([]);
      });
    void listLocations(locale, workspace, { isActive: true }, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setLocations(res.results.filter((loc) => loc.is_active));
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setLocations([]);
      });
    void listProviders(locale, workspace, { isActive: true }, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setProviders(res.results.filter((prov) => prov.is_active));
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setProviders([]);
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

  // Load occurrences page.
  useEffect(() => {
    const controller = new AbortController();
    void listOccurrences(locale, workspace, {
      serviceId: filterServiceId || undefined,
      locationId: filterLocationId || undefined,
      status: filterStatus || undefined,
      cursor,
      limit: 25,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted) return;
        setOccurrences(page.results);
        setNextCursor(extractCursorParam(page.next));
        setPrevCursor(extractCursorParam(page.previous));
        setEntitlementDisabled(false);
        setLoadError(false);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (error instanceof OccurrenceApiError) {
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
    filterServiceId,
    filterLocationId,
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
    const handleCapacityUpdated = () => {
      setRevision((value) => value + 1);
    };
    window.addEventListener("pagehide", abortAll);
    window.addEventListener("workspace-authority-lost", abortAll);
    window.addEventListener("modora-capacity-updated", handleCapacityUpdated);
    return () => {
      abortAll();
      window.removeEventListener("pagehide", abortAll);
      window.removeEventListener("workspace-authority-lost", abortAll);
      window.removeEventListener(
        "modora-capacity-updated",
        handleCapacityUpdated,
      );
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
    createKeyRef.current = null;
    updateKeyRef.current = null;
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
    if (error instanceof OccurrenceApiError) {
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
          if (item.field === "title") {
            mapped["title.en"] = item.message || copy.validationSummary;
            mapped["title.ar"] = item.message || copy.validationSummary;
          } else if (
            item.field === "service_id" ||
            item.field === "location_id" ||
            item.field === "provider_id" ||
            item.field === "starts_at" ||
            item.field === "ends_at" ||
            item.field === "total_capacity" ||
            item.field === "title.en" ||
            item.field === "title.ar" ||
            item.field === "code" ||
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
      const snapshot = await getOccurrence(
        locale,
        workspace,
        id,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applyRecordToForm(snapshot.occurrence, snapshot.etag);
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

    const localErrors: Partial<Record<FieldName, string>> = {};
    if (!editingId && !serviceId) {
      localErrors.service_id = copy.invalidService;
    }
    if (!locationId) {
      localErrors.location_id = copy.invalidLocation;
    }
    const selectedTz =
      locations.find((item) => item.id === locationId)?.time_zone ??
      editingTimeZoneRef.current ??
      undefined;
    const startsChanged = !editingId || startsAt !== initialStartsAtRef.current;
    const endsChanged = !editingId || endsAt !== initialEndsAtRef.current;
    const startsIso = startsChanged
      ? toRfc3339NoFraction(startsAt, selectedTz)
      : null;
    if (startsChanged && !startsIso) {
      localErrors.starts_at = copy.invalidStartsAt;
    }
    const trimmedEnds = endsAt.trim();
    const endsIso =
      endsChanged && trimmedEnds
        ? toRfc3339NoFraction(trimmedEnds, selectedTz)
        : null;
    if (endsChanged && trimmedEnds && !endsIso) {
      localErrors.ends_at = copy.invalidEndsAt;
    } else if (
      startsChanged &&
      endsChanged &&
      startsIso &&
      endsIso &&
      Date.parse(endsIso) <= Date.parse(startsIso)
    ) {
      localErrors.ends_at = copy.invalidEndsAt;
    }
    const parsedCapacity = Number(totalCapacity);
    if (
      !totalCapacity.trim() ||
      !Number.isInteger(parsedCapacity) ||
      parsedCapacity < MIN_CAPACITY ||
      parsedCapacity > MAX_CAPACITY
    ) {
      localErrors.total_capacity = copy.invalidCapacity;
    }
    const normalizedCode = code.trim().toLowerCase();
    if (normalizedCode && !CODE_REGEX.test(normalizedCode)) {
      localErrors.code = copy.invalidCode;
    }
    if (Object.keys(localErrors).length > 0) {
      setFieldErrors(localErrors);
      setSubmitError("validation");
      if (localErrors.service_id) serviceSelectRef.current?.focus();
      else if (localErrors.total_capacity) capacityInputRef.current?.focus();
      return;
    }

    const titlePayload = buildLocalizedPayload(titleEn, titleAr);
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
        const patch: OccurrencePatchPayload = {
          location_id: locationId,
          provider_id: providerId || null,
          title: titlePayload,
          code: normalizedCode || null,
          ...(startsChanged && startsIso ? { starts_at: startsIso } : {}),
          ...(endsChanged && endsIso ? { ends_at: endsIso } : {}),
          total_capacity: parsedCapacity,
          is_public: isPublic,
          branch_id: resolvedBranchId,
          department_id: resolvedDeptId,
        };
        await updateOccurrence(
          locale,
          workspace,
          editingId,
          patch,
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
        const payload: OccurrenceCreatePayload = {
          service_id: serviceId,
          location_id: locationId,
          provider_id: providerId || null,
          starts_at: startsIso!,
          ...(endsIso ? { ends_at: endsIso } : {}),
          total_capacity: parsedCapacity,
          is_public: isPublic,
          ...(Object.keys(titlePayload).length > 0
            ? { title: titlePayload }
            : {}),
          code: normalizedCode || null,
          branch_id: resolvedBranchId,
          department_id: resolvedDeptId,
        };
        await createOccurrence(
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
    item: OccurrenceRecord,
    action: "close" | "reopen",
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
      const fn = action === "close" ? closeOccurrence : reopenOccurrence;
      await fn(
        locale,
        workspace,
        item.id,
        crypto.randomUUID(),
        `"v${item.version}"`,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      setNotice(action === "close" ? "closed" : "reopened");
      if (editingId === item.id) resetForm();
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      handleApiError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  function openCancelDialog(item: OccurrenceRecord) {
    setCancelTarget(item);
    cancelKeyRef.current = crypto.randomUUID();
    setNotice(null);
    setSubmitError(null);
    setStaleConflict(false);
    cancelDialogRef.current?.showModal();
  }

  function closeCancelDialog() {
    cancelDialogRef.current?.close();
    setCancelTarget(null);
  }

  async function confirmCancel() {
    if (!cancelTarget || busy) return;
    const target = cancelTarget;
    const key = cancelKeyRef.current || crypto.randomUUID();
    cancelDialogRef.current?.close();
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setNotice(null);
    setSubmitError(null);
    try {
      await cancelOccurrence(
        locale,
        workspace,
        target.id,
        key,
        `"v${target.version}"`,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      setCancelTarget(null);
      if (editingId === target.id) resetForm();
      setNotice("cancelled");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      setCancelTarget(null);
      handleApiError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  const hasActiveFilters = Boolean(
    filterServiceId || filterLocationId || filterStatus,
  );
  const selectedLocation = locations.find((item) => item.id === locationId);
  const availableDepartments = branchId
    ? departments.filter((d) => d.branch_id === branchId)
    : [];
  const lockBranchToLocation = Boolean(selectedLocation?.branch_id);
  const lockDeptToLocation = Boolean(selectedLocation?.department_id);

  return (
    <section
      className="workspace-occurrences"
      aria-labelledby="occurrences-heading"
    >
      <div className="profile-header">
        <h2 id="occurrences-heading" tabIndex={-1}>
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
            {canWrite && services.length > 0 && (
              <label>
                {copy.filterService}
                <select
                  value={filterServiceId}
                  onChange={(event) => {
                    setFilterServiceId(event.target.value);
                    setCursor(null);
                  }}
                >
                  <option value="">{copy.allServices}</option>
                  {services.map((svc) => (
                    <option key={svc.id} value={svc.id}>
                      {occurrenceLocalizedLabel(svc.name, locale)}
                    </option>
                  ))}
                </select>
              </label>
            )}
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
                      {occurrenceLocalizedLabel(loc.name, locale)}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label>
              {copy.filterStatus}
              <select
                value={filterStatus}
                onChange={(event) => {
                  setFilterStatus(event.target.value as "" | OccurrenceStatus);
                  setCursor(null);
                }}
              >
                <option value="">{copy.allStatuses}</option>
                {OCCURRENCE_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {copy.statuses[status]}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {staleConflict && (
            <div className="profile-banner" role="alert">
              <p>{copy.staleConflict}</p>
              <div className="registration-actions">
                <button
                  type="button"
                  onClick={() => {
                    if (editingId) {
                      void startEdit(editingId);
                      setRevision((value) => value + 1);
                    } else {
                      setStaleConflict(false);
                      triggerReloadList();
                    }
                  }}
                >
                  {editingId ? copy.reloadItem : copy.reload}
                </button>
              </div>
            </div>
          )}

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

          {occurrences.length === 0 ? (
            <p>{hasActiveFilters ? copy.emptyFiltered : copy.empty}</p>
          ) : (
            <ul className="location-list" aria-label={copy.heading}>
              {occurrences.map((item) => {
                const titleText = occurrenceLocalizedLabel(item.title, locale);
                const serviceText =
                  occurrenceLocalizedLabel(item.service_name, locale) ||
                  item.service_id;
                const locationText =
                  occurrenceLocalizedLabel(item.location_name, locale) ||
                  item.location_id;
                const providerText = item.provider_name
                  ? occurrenceLocalizedLabel(item.provider_name, locale)
                  : "";
                return (
                  <li key={item.id} className="location-card">
                    <div className="location-card-header">
                      <strong>
                        <bdi>{serviceText}</bdi>
                        {titleText ? (
                          <>
                            {" — "}
                            <bdi>{titleText}</bdi>
                          </>
                        ) : null}
                      </strong>
                      <div className="location-badges">
                        {item.code && (
                          <span className="location-badge">
                            <bdi dir="ltr">{item.code}</bdi>
                          </span>
                        )}
                        <span className="location-badge">
                          <bdi dir="ltr">{item.time_zone}</bdi>
                        </span>
                        <span className="location-badge">
                          {item.is_public
                            ? copy.publicBadge
                            : copy.privateBadge}
                        </span>
                        <span className="location-badge">
                          {copy.statuses[item.status]}
                        </span>
                      </div>
                    </div>
                    <p className="profile-hint">
                      <bdi>{locationText}</bdi>
                      {providerText ? (
                        <>
                          {" · "}
                          <bdi>{providerText}</bdi>
                        </>
                      ) : null}
                    </p>
                    <p className="profile-hint">
                      <time dateTime={item.starts_at} dir="ltr">
                        {formatDisplayInstant(item.local_starts_at)}
                      </time>
                      {" – "}
                      <time dateTime={item.ends_at} dir="ltr">
                        {formatDisplayInstant(item.local_ends_at)}
                      </time>
                    </p>
                    <p className="profile-hint">
                      {copy.seatsSummary}:{" "}
                      <bdi dir="ltr">
                        {item.remaining_capacity} / {item.total_capacity}
                      </bdi>{" "}
                      ({copy.reservedLabel}:{" "}
                      <bdi dir="ltr">{item.reserved_quantity}</bdi>)
                    </p>
                    {canWrite && item.status !== "cancelled" && (
                      <div className="registration-actions">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void startEdit(item.id)}
                        >
                          {copy.edit}
                        </button>
                        {item.status === "scheduled" ? (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void runTransition(item, "close")}
                          >
                            {copy.close}
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void runTransition(item, "reopen")}
                          >
                            {copy.reopen}
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => openCancelDialog(item)}
                        >
                          {copy.cancelOccurrence}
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

              {submitError === "validation" && (
                <p role="alert">{copy.validationSummary}</p>
              )}

              {services.length === 0 && !editingId ? (
                <p className="profile-hint">{copy.noCapacityServices}</p>
              ) : locations.length === 0 && !editingId ? (
                <p className="profile-hint">{copy.noActiveLocations}</p>
              ) : (
                <form onSubmit={(event) => void handleSubmit(event)} noValidate>
                  <div>
                    <label htmlFor="occurrence-service">{copy.service}</label>
                    <select
                      id="occurrence-service"
                      ref={serviceSelectRef}
                      value={serviceId}
                      disabled={busy || Boolean(editingId)}
                      aria-invalid={Boolean(fieldErrors.service_id)}
                      aria-describedby={
                        fieldErrors.service_id
                          ? "occurrence-service-error"
                          : editingId
                            ? "occurrence-service-hint"
                            : undefined
                      }
                      onChange={(event) => {
                        setServiceId(event.target.value);
                        clearFieldError("service_id");
                      }}
                    >
                      <option value="">{copy.selectService}</option>
                      {services.map((svc) => (
                        <option key={svc.id} value={svc.id}>
                          {occurrenceLocalizedLabel(svc.name, locale)}
                        </option>
                      ))}
                    </select>
                    {editingId && (
                      <p id="occurrence-service-hint" className="profile-hint">
                        {copy.serviceImmutableHint}
                      </p>
                    )}
                    {fieldErrors.service_id && (
                      <p
                        id="occurrence-service-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.service_id}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="occurrence-location">{copy.location}</label>
                    <select
                      id="occurrence-location"
                      value={locationId}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.location_id)}
                      aria-describedby={
                        fieldErrors.location_id
                          ? "occurrence-location-error"
                          : undefined
                      }
                      onChange={(event) =>
                        handleLocationChange(event.target.value)
                      }
                    >
                      <option value="">{copy.selectLocation}</option>
                      {locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {occurrenceLocalizedLabel(loc.name, locale)} (
                          {loc.time_zone})
                        </option>
                      ))}
                    </select>
                    {fieldErrors.location_id && (
                      <p
                        id="occurrence-location-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.location_id}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="occurrence-provider">{copy.provider}</label>
                    <select
                      id="occurrence-provider"
                      value={providerId}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.provider_id)}
                      aria-describedby={
                        fieldErrors.provider_id
                          ? "occurrence-provider-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setProviderId(event.target.value);
                        clearFieldError("provider_id");
                      }}
                    >
                      <option value="">{copy.noProvider}</option>
                      {providers.map((prov) => (
                        <option key={prov.id} value={prov.id}>
                          {occurrenceLocalizedLabel(prov.display_name, locale)}
                        </option>
                      ))}
                    </select>
                    {fieldErrors.provider_id && (
                      <p
                        id="occurrence-provider-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.provider_id}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="occurrence-starts-at">
                      {copy.startsAt}
                    </label>
                    <input
                      id="occurrence-starts-at"
                      type="datetime-local"
                      dir="ltr"
                      value={startsAt}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.starts_at)}
                      aria-describedby={
                        fieldErrors.starts_at
                          ? "occurrence-starts-at-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setStartsAt(event.target.value);
                        clearFieldError("starts_at");
                      }}
                    />
                    {fieldErrors.starts_at && (
                      <p
                        id="occurrence-starts-at-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.starts_at}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="occurrence-ends-at">{copy.endsAt}</label>
                    <input
                      id="occurrence-ends-at"
                      type="datetime-local"
                      dir="ltr"
                      value={endsAt}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.ends_at)}
                      aria-describedby={
                        fieldErrors.ends_at
                          ? "occurrence-ends-at-error"
                          : "occurrence-ends-at-hint"
                      }
                      onChange={(event) => {
                        setEndsAt(event.target.value);
                        clearFieldError("ends_at");
                      }}
                    />
                    <p id="occurrence-ends-at-hint" className="profile-hint">
                      {copy.endsAtHint}
                    </p>
                    {fieldErrors.ends_at && (
                      <p
                        id="occurrence-ends-at-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.ends_at}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="occurrence-capacity">
                      {copy.totalCapacity}
                    </label>
                    <input
                      id="occurrence-capacity"
                      ref={capacityInputRef}
                      type="number"
                      min={MIN_CAPACITY}
                      max={MAX_CAPACITY}
                      step={1}
                      dir="ltr"
                      value={totalCapacity}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.total_capacity)}
                      aria-describedby={
                        fieldErrors.total_capacity
                          ? "occurrence-capacity-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setTotalCapacity(event.target.value);
                        clearFieldError("total_capacity");
                      }}
                    />
                    {fieldErrors.total_capacity && (
                      <p
                        id="occurrence-capacity-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.total_capacity}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="occurrence-title-en">{copy.titleEn}</label>
                    <input
                      id="occurrence-title-en"
                      dir="ltr"
                      lang="en"
                      maxLength={120}
                      value={titleEn}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors["title.en"])}
                      aria-describedby={
                        fieldErrors["title.en"]
                          ? "occurrence-title-en-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setTitleEn(event.target.value);
                        clearFieldError("title.en");
                      }}
                    />
                    {fieldErrors["title.en"] && (
                      <p
                        id="occurrence-title-en-error"
                        className="profile-field-error"
                      >
                        {fieldErrors["title.en"]}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="occurrence-title-ar">{copy.titleAr}</label>
                    <input
                      id="occurrence-title-ar"
                      dir="rtl"
                      lang="ar"
                      maxLength={120}
                      value={titleAr}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors["title.ar"])}
                      aria-describedby={
                        fieldErrors["title.ar"]
                          ? "occurrence-title-ar-error"
                          : undefined
                      }
                      onChange={(event) => {
                        setTitleAr(event.target.value);
                        clearFieldError("title.ar");
                      }}
                    />
                    {fieldErrors["title.ar"] && (
                      <p
                        id="occurrence-title-ar-error"
                        className="profile-field-error"
                      >
                        {fieldErrors["title.ar"]}
                      </p>
                    )}
                  </div>

                  <div>
                    <label htmlFor="occurrence-code">{copy.code}</label>
                    <input
                      id="occurrence-code"
                      dir="ltr"
                      value={code}
                      disabled={busy}
                      aria-invalid={Boolean(fieldErrors.code)}
                      aria-describedby={
                        fieldErrors.code
                          ? "occurrence-code-error"
                          : "occurrence-code-hint"
                      }
                      onChange={(event) => {
                        setCode(event.target.value);
                        clearFieldError("code");
                      }}
                    />
                    <p id="occurrence-code-hint" className="profile-hint">
                      {copy.codeHint}
                    </p>
                    {fieldErrors.code && (
                      <p
                        id="occurrence-code-error"
                        className="profile-field-error"
                      >
                        {fieldErrors.code}
                      </p>
                    )}
                  </div>

                  <div>
                    <label>
                      <input
                        type="checkbox"
                        checked={isPublic}
                        disabled={busy}
                        onChange={(event) => {
                          setIsPublic(event.target.checked);
                          setNotice(null);
                          setSubmitError(null);
                          createKeyRef.current = null;
                          updateKeyRef.current = null;
                        }}
                      />{" "}
                      {copy.isPublic}
                    </label>
                  </div>

                  {branches.length > 0 && (
                    <>
                      <div>
                        <label htmlFor="occurrence-branch">{copy.branch}</label>
                        <select
                          id="occurrence-branch"
                          value={branchId}
                          disabled={busy || lockBranchToLocation}
                          aria-invalid={Boolean(fieldErrors.branch_id)}
                          aria-describedby={
                            fieldErrors.branch_id
                              ? "occurrence-branch-error"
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
                            id="occurrence-branch-error"
                            className="profile-field-error"
                          >
                            {fieldErrors.branch_id}
                          </p>
                        )}
                      </div>

                      {branchId && availableDepartments.length > 0 && (
                        <div>
                          <label htmlFor="occurrence-department">
                            {copy.department}
                          </label>
                          <select
                            id="occurrence-department"
                            value={departmentId}
                            disabled={busy || lockDeptToLocation}
                            aria-invalid={Boolean(fieldErrors.department_id)}
                            aria-describedby={
                              fieldErrors.department_id
                                ? "occurrence-department-error"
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
                              id="occurrence-department-error"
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
                ref={cancelDialogRef}
                aria-labelledby="occurrence-cancel-title"
                aria-describedby="occurrence-cancel-description"
                onCancel={() => setCancelTarget(null)}
              >
                <h2 id="occurrence-cancel-title">{copy.confirmCancelTitle}</h2>
                <p id="occurrence-cancel-description">
                  {copy.confirmCancelBody}
                  {cancelTarget && (
                    <>
                      {" "}
                      <strong>
                        <bdi>
                          {occurrenceLocalizedLabel(
                            cancelTarget.title,
                            locale,
                          ) ||
                            occurrenceLocalizedLabel(
                              cancelTarget.service_name,
                              locale,
                            )}
                        </bdi>
                      </strong>
                    </>
                  )}
                </p>
                <div className="registration-actions">
                  <button type="button" onClick={closeCancelDialog}>
                    {copy.cancel}
                  </button>
                  <button type="button" onClick={() => void confirmCancel()}>
                    {copy.confirmCancel}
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
