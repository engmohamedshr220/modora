import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { providerMessages, type Locale } from "../i18n/messages";
import {
  CatalogError,
  createDepartmentProviderAssignment,
  createProvider,
  createProviderAssignment,
  deleteDepartmentProviderAssignment,
  deleteProviderAssignment,
  getProvider,
  listDepartmentProviderAssignments,
  listLocations,
  listProviderAssignments,
  listProviders,
  listServices,
  updateDepartmentProviderAssignment,
  updateProvider,
  type DepartmentProviderAssignmentPage,
  type DepartmentProviderAssignmentRecord,
  type LocalizedText,
  type LocationRecord,
  type ProviderAssignmentPage,
  type ProviderPage,
  type ProviderRecord,
  type ServiceRecord,
} from "./catalogApi";
import {
  listBranches,
  listDepartments,
  orgLocalizedLabel,
  type BranchRecord,
  type DepartmentRecord,
} from "./organizationApi";

type FieldName = "display_name.en" | "display_name.ar";

function buildLocalizedPayload(en: string, ar: string): LocalizedText {
  const result: LocalizedText = {};
  const trimmedEn = en.trim();
  const trimmedAr = ar.trim();
  if (trimmedEn) result.en = trimmedEn;
  if (trimmedAr) result.ar = trimmedAr;
  return result;
}

function localizedLabel(value: LocalizedText, locale: Locale): string {
  const primary = value[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? value.en : value.ar)?.trim();
  return fallback || "";
}

function futureTimestamp(seconds: number): number {
  return Date.now() + seconds * 1000;
}

export function WorkspaceProviders({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = providerMessages[locale];

  const [providerPage, setProviderPage] = useState<ProviderPage | null>(null);
  const [providerCursor, setProviderCursor] = useState<string | null>(null);
  const [allProviders, setAllProviders] = useState<ProviderRecord[]>([]);
  const [assignmentPage, setAssignmentPage] =
    useState<ProviderAssignmentPage | null>(null);
  const [assignmentCursor, setAssignmentCursor] = useState<string | null>(null);
  const [deptAssignmentPage, setDeptAssignmentPage] =
    useState<DepartmentProviderAssignmentPage | null>(null);
  const [deptAssignmentCursor, setDeptAssignmentCursor] = useState<
    string | null
  >(null);
  const [branches, setBranches] = useState<BranchRecord[]>([]);
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);
  const [filterBranchId, setFilterBranchId] = useState("");
  const [filterDepartmentId, setFilterDepartmentId] = useState("");
  const [services, setServices] = useState<ServiceRecord[]>([]);
  const [locations, setLocations] = useState<LocationRecord[]>([]);
  const [revision, setRevision] = useState(0);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingEtag, setEditingEtag] = useState<string | null>(null);
  const [displayNameEn, setDisplayNameEn] = useState("");
  const [displayNameAr, setDisplayNameAr] = useState("");
  const [linkCurrentMember, setLinkCurrentMember] = useState(false);
  const [isActive, setIsActive] = useState(true);

  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<"created" | "saved" | null>(null);
  const [staleConflict, setStaleConflict] = useState(false);
  const [submitError, setSubmitError] = useState<
    "validation" | "conflict" | "limited" | "unavailable" | null
  >(null);
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<FieldName, string>>
  >({});

  const [assignProviderId, setAssignProviderId] = useState("");
  const [assignServiceId, setAssignServiceId] = useState("");
  const [assignLocationId, setAssignLocationId] = useState("");
  const [assignBusy, setAssignBusy] = useState(false);
  const [assignNotice, setAssignNotice] = useState<
    "assigned" | "unassigned" | null
  >(null);
  const [assignError, setAssignError] = useState<
    "missing" | "duplicate" | "limited" | "unavailable" | null
  >(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const [deptAssignProviderId, setDeptAssignProviderId] = useState("");
  const [deptAssignBranchId, setDeptAssignBranchId] = useState("");
  const [deptAssignDepartmentId, setDeptAssignDepartmentId] = useState("");
  const [deptAssignPrimary, setDeptAssignPrimary] = useState(false);
  const [deptBusy, setDeptBusy] = useState(false);
  const [deptNotice, setDeptNotice] = useState<
    "deptAssigned" | "deptUpdated" | "deptRemoved" | null
  >(null);
  const [deptStaleConflict, setDeptStaleConflict] = useState(false);
  const [deptError, setDeptError] = useState<
    | "missing"
    | "duplicate"
    | "inactive"
    | "invalid_scope"
    | "limited"
    | "unavailable"
    | null
  >(null);
  const [confirmDeleteDeptId, setConfirmDeleteDeptId] = useState<string | null>(
    null,
  );

  const pending = useRef<AbortController | null>(null);
  const deptPending = useRef<AbortController | null>(null);
  const deptEtags = useRef<Map<string, string>>(new Map());
  const generation = useRef(0);
  const deptGeneration = useRef(0);
  const nameEnInput = useRef<HTMLInputElement>(null);
  const nameArInput = useRef<HTMLInputElement>(null);

  const resetProviderForm = useCallback(() => {
    setEditingId(null);
    setEditingEtag(null);
    setDisplayNameEn("");
    setDisplayNameAr("");
    setLinkCurrentMember(false);
    setIsActive(true);
    setFieldErrors({});
    setStaleConflict(false);
    setSubmitError(null);
  }, []);

  const applyRecordToForm = useCallback(
    (record: ProviderRecord, etag: string) => {
      setEditingId(record.id);
      setEditingEtag(etag);
      setDisplayNameEn(record.display_name.en ?? "");
      setDisplayNameAr(record.display_name.ar ?? "");
      setIsActive(record.is_active);
      setFieldErrors({});
      setStaleConflict(false);
      setSubmitError(null);
      setNotice(null);
    },
    [],
  );

  useEffect(() => {
    const controller = new AbortController();
    const isUnfiltered = !filterBranchId && !filterDepartmentId;
    void Promise.all([
      listProviders(
        locale,
        workspace,
        {
          cursor: providerCursor,
          ...(filterBranchId ? { branchId: filterBranchId } : {}),
          ...(filterDepartmentId ? { departmentId: filterDepartmentId } : {}),
        },
        controller.signal,
      ),
      listProviderAssignments(
        locale,
        workspace,
        { cursor: assignmentCursor },
        controller.signal,
      ),
      listServices(locale, workspace, {}, controller.signal).catch(() => ({
        results: [] as ServiceRecord[],
        next: null,
        previous: null,
      })),
      listLocations(locale, workspace, {}, controller.signal).catch(() => ({
        results: [] as LocationRecord[],
        next: null,
        previous: null,
      })),
      listBranches(locale, workspace, {
        status: "active",
        limit: 100,
        signal: controller.signal,
      }).catch(() => ({
        results: [] as BranchRecord[],
        next: null,
        previous: null,
      })),
      listDepartments(locale, workspace, {
        status: "active",
        limit: 100,
        signal: controller.signal,
      }).catch(() => ({
        results: [] as DepartmentRecord[],
        next: null,
        previous: null,
      })),
      listDepartmentProviderAssignments(
        locale,
        workspace,
        { cursor: deptAssignmentCursor },
        controller.signal,
      ).catch(() => ({
        results: [] as DepartmentProviderAssignmentRecord[],
        next: null,
        previous: null,
      })),
    ])
      .then(
        ([
          providersRes,
          assignmentsRes,
          servicesRes,
          locationsRes,
          branchesRes,
          departmentsRes,
          deptAssignmentsRes,
        ]) => {
          if (controller.signal.aborted) return;
          setProviderPage(providersRes);
          if (isUnfiltered && !providerCursor) {
            setAllProviders(providersRes.results);
          } else {
            setAllProviders((prev) => {
              const merged = new Map(prev.map((item) => [item.id, item]));
              for (const item of providersRes.results) {
                merged.set(item.id, item);
              }
              return Array.from(merged.values());
            });
          }
          setAssignmentPage(assignmentsRes);
          setServices(servicesRes.results);
          setLocations(locationsRes.results);
          setBranches(branchesRes.results);
          setDepartments(departmentsRes.results);
          setDeptAssignmentPage(deptAssignmentsRes);
          const nextEtags = new Map<string, string>();
          for (const row of deptAssignmentsRes.results) {
            nextEtags.set(row.id, `"v${row.version}"`);
          }
          deptEtags.current = nextEtags;
          setLoadError(false);
          setLoading(false);
        },
      )
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (
          error instanceof CatalogError &&
          (error.code === "authentication_required" ||
            error.code === "not_found")
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        setLoadError(true);
        setLoading(false);
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    providerCursor,
    assignmentCursor,
    deptAssignmentCursor,
    filterBranchId,
    filterDepartmentId,
    revision,
  ]);

  useEffect(() => {
    const abortAll = () => {
      generation.current += 1;
      deptGeneration.current += 1;
      pending.current?.abort();
      deptPending.current?.abort();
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

  function triggerReload() {
    setLoading(true);
    setLoadError(false);
    setRevision((value) => value + 1);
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
      const snapshot = await getProvider(
        locale,
        workspace,
        id,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applyRecordToForm(snapshot.provider, snapshot.etag);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (
        error instanceof CatalogError &&
        error.code === "authentication_required"
      ) {
        window.dispatchEvent(new Event("workspace-authority-lost"));
        return;
      }
      setSubmitError("unavailable");
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  async function handleProviderSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;

    setNotice(null);
    setStaleConflict(false);
    setSubmitError(null);

    const namePayload = buildLocalizedPayload(displayNameEn, displayNameAr);
    if (Object.keys(namePayload).length === 0) {
      setFieldErrors({
        "display_name.en": copy.invalidName,
        "display_name.ar": copy.invalidName,
      });
      setSubmitError("validation");
      if (locale === "ar") nameArInput.current?.focus();
      else nameEnInput.current?.focus();
      return;
    }

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setFieldErrors({});

    try {
      if (editingId && editingEtag) {
        await updateProvider(
          locale,
          workspace,
          editingId,
          {
            display_name: namePayload,
            is_active: isActive,
          },
          editingEtag,
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetProviderForm();
        setNotice("saved");
      } else {
        await createProvider(
          locale,
          workspace,
          {
            display_name: namePayload,
            ...(linkCurrentMember ? { link_current_member: true } : {}),
            is_active: isActive,
            key: crypto.randomUUID(),
          },
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetProviderForm();
        setNotice("created");
      }
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof CatalogError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (
          error.code === "precondition_failed" ||
          error.code === "precondition_required"
        ) {
          setStaleConflict(true);
          return;
        }
        if (error.code === "conflict") {
          setSubmitError("conflict");
          return;
        }
        if (error.code === "validation_error") {
          const mapped: Partial<Record<FieldName, string>> = {};
          for (const item of error.errors) {
            if (item.field === "display_name") {
              mapped["display_name.en"] = item.message || copy.invalidName;
              mapped["display_name.ar"] = item.message || copy.invalidName;
            } else if (
              item.field === "display_name.en" ||
              item.field === "display_name.ar"
            ) {
              mapped[item.field] = item.message || copy.invalidField;
            }
          }
          setFieldErrors(mapped);
          setSubmitError("validation");
          return;
        }
        if (error.code === "rate_limited") {
          setSubmitError("limited");
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          return;
        }
      }
      setSubmitError("unavailable");
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  async function handleAssignSubmit(event: FormEvent) {
    event.preventDefault();
    if (assignBusy || deadline) return;

    setAssignNotice(null);
    setAssignError(null);

    if (!assignProviderId || !assignServiceId || !assignLocationId) {
      setAssignError("missing");
      return;
    }

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setAssignBusy(true);

    try {
      await createProviderAssignment(
        locale,
        workspace,
        {
          provider_id: assignProviderId,
          service_id: assignServiceId,
          location_id: assignLocationId,
          key: crypto.randomUUID(),
        },
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      setAssignNotice("assigned");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof CatalogError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (error.code === "conflict") {
          setAssignError("duplicate");
          return;
        }
        if (error.code === "rate_limited") {
          setAssignError("limited");
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          return;
        }
      }
      setAssignError("unavailable");
    } finally {
      if (started === generation.current) setAssignBusy(false);
    }
  }

  async function handleUnassign(id: string) {
    if (assignBusy) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setAssignBusy(true);
    setAssignNotice(null);
    setAssignError(null);

    try {
      await deleteProviderAssignment(locale, workspace, id, controller.signal);
      if (started !== generation.current || controller.signal.aborted) return;
      setConfirmDeleteId(null);
      setAssignNotice("unassigned");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (
        error instanceof CatalogError &&
        error.code === "authentication_required"
      ) {
        window.dispatchEvent(new Event("workspace-authority-lost"));
        return;
      }
      setAssignError("unavailable");
    } finally {
      if (started === generation.current) setAssignBusy(false);
    }
  }

  const providerOptions =
    allProviders.length > 0 ? allProviders : (providerPage?.results ?? []);

  async function handleDeptAssignSubmit(event: FormEvent) {
    event.preventDefault();
    if (deptBusy || deadline) return;

    setDeptNotice(null);
    setDeptStaleConflict(false);
    setDeptError(null);

    if (
      !deptAssignProviderId ||
      !deptAssignBranchId ||
      !deptAssignDepartmentId
    ) {
      setDeptError("missing");
      return;
    }

    deptPending.current?.abort();
    const controller = new AbortController();
    deptPending.current = controller;
    const started = ++deptGeneration.current;
    setDeptBusy(true);

    try {
      const snapshot = await createDepartmentProviderAssignment(
        locale,
        workspace,
        {
          provider_id: deptAssignProviderId,
          branch_id: deptAssignBranchId,
          department_id: deptAssignDepartmentId,
          is_primary: deptAssignPrimary,
          key: crypto.randomUUID(),
        },
        controller.signal,
      );
      if (started !== deptGeneration.current || controller.signal.aborted) {
        return;
      }
      deptEtags.current.set(snapshot.assignment.id, snapshot.etag);
      setDeptAssignPrimary(false);
      setDeptNotice("deptAssigned");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== deptGeneration.current || controller.signal.aborted) {
        return;
      }
      if (error instanceof CatalogError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (error.code === "conflict") {
          const targetProvider = providerOptions.find(
            (item) => item.id === deptAssignProviderId,
          );
          setDeptError(
            targetProvider && !targetProvider.is_active
              ? "inactive"
              : "duplicate",
          );
          return;
        }
        if (error.code === "validation_error") {
          setDeptError("invalid_scope");
          return;
        }
        if (error.code === "rate_limited") {
          setDeptError("limited");
          if (error.retryAfter > 0) {
            setDeadline(futureTimestamp(error.retryAfter));
          }
          return;
        }
      }
      setDeptError("unavailable");
    } finally {
      if (started === deptGeneration.current) setDeptBusy(false);
    }
  }

  async function handleToggleDeptPrimary(
    item: DepartmentProviderAssignmentRecord,
    nextPrimary: boolean,
  ) {
    if (deptBusy || deadline) return;
    deptPending.current?.abort();
    const controller = new AbortController();
    deptPending.current = controller;
    const started = ++deptGeneration.current;
    setDeptBusy(true);
    setDeptNotice(null);
    setDeptStaleConflict(false);
    setDeptError(null);

    try {
      const etag = deptEtags.current.get(item.id) ?? `"v${item.version}"`;
      const snapshot = await updateDepartmentProviderAssignment(
        locale,
        workspace,
        item.id,
        { is_primary: nextPrimary },
        etag,
        controller.signal,
      );
      if (started !== deptGeneration.current || controller.signal.aborted) {
        return;
      }
      deptEtags.current.set(snapshot.assignment.id, snapshot.etag);
      setDeptNotice("deptUpdated");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== deptGeneration.current || controller.signal.aborted) {
        return;
      }
      if (error instanceof CatalogError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (
          error.code === "precondition_failed" ||
          error.code === "precondition_required"
        ) {
          setDeptStaleConflict(true);
          return;
        }
        if (error.code === "rate_limited") {
          setDeptError("limited");
          if (error.retryAfter > 0) {
            setDeadline(futureTimestamp(error.retryAfter));
          }
          return;
        }
      }
      setDeptError("unavailable");
    } finally {
      if (started === deptGeneration.current) setDeptBusy(false);
    }
  }

  async function handleRemoveDeptAssignment(id: string) {
    if (deptBusy || deadline) return;
    deptPending.current?.abort();
    const controller = new AbortController();
    deptPending.current = controller;
    const started = ++deptGeneration.current;
    setDeptBusy(true);
    setDeptNotice(null);
    setDeptStaleConflict(false);
    setDeptError(null);

    try {
      await deleteDepartmentProviderAssignment(
        locale,
        workspace,
        id,
        controller.signal,
      );
      if (started !== deptGeneration.current || controller.signal.aborted) {
        return;
      }
      deptEtags.current.delete(id);
      setConfirmDeleteDeptId(null);
      setDeptNotice("deptRemoved");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== deptGeneration.current || controller.signal.aborted) {
        return;
      }
      if (
        error instanceof CatalogError &&
        error.code === "authentication_required"
      ) {
        window.dispatchEvent(new Event("workspace-authority-lost"));
        return;
      }
      setDeptError("unavailable");
    } finally {
      if (started === deptGeneration.current) setDeptBusy(false);
    }
  }

  const providerMap = new Map(
    providerOptions.map((p) => [
      p.id,
      localizedLabel(p.display_name, locale) || p.id,
    ]),
  );
  const serviceMap = new Map(
    services.map((s) => [s.id, localizedLabel(s.name, locale) || s.id]),
  );
  const locationMap = new Map(
    locations.map((l) => [l.id, localizedLabel(l.name, locale) || l.id]),
  );
  const branchMap = new Map(
    branches.map((b) => [b.id, orgLocalizedLabel(b.name, locale) || b.code]),
  );
  const departmentMap = new Map(
    departments.map((d) => [d.id, orgLocalizedLabel(d.name, locale) || d.code]),
  );
  const filterDepartments = filterBranchId
    ? departments.filter((d) => d.branch_id === filterBranchId)
    : departments;
  const assignDepartments = deptAssignBranchId
    ? departments.filter((d) => d.branch_id === deptAssignBranchId)
    : [];
  const hasOrgFilters =
    branches.length > 0 ||
    departments.length > 0 ||
    Boolean(filterBranchId) ||
    Boolean(filterDepartmentId);
  const hasActiveOrgUnits = branches.length > 0 && departments.length > 0;

  return (
    <section
      className="workspace-providers"
      aria-labelledby="providers-heading"
    >
      <h2 id="providers-heading" tabIndex={-1}>
        {copy.heading}
      </h2>

      {loading && <p role="status">{copy.loading}</p>}

      {!loading && loadError && (
        <div className="profile-banner" role="alert">
          <p>{copy.loadFailed}</p>
          <div className="registration-actions">
            <button type="button" onClick={triggerReload}>
              {copy.reload}
            </button>
          </div>
        </div>
      )}

      {!loading && !loadError && providerPage && assignmentPage && (
        <>
          {hasOrgFilters && (
            <div className="registration-actions">
              <div>
                <label htmlFor="provider-filter-branch">
                  {copy.branchFilterLabel}
                </label>
                <select
                  id="provider-filter-branch"
                  value={filterBranchId}
                  onChange={(event) => {
                    const nextBranch = event.target.value;
                    setFilterBranchId(nextBranch);
                    setProviderCursor(null);
                    if (
                      nextBranch &&
                      filterDepartmentId &&
                      !departments.some(
                        (d) =>
                          d.id === filterDepartmentId &&
                          d.branch_id === nextBranch,
                      )
                    ) {
                      setFilterDepartmentId("");
                    }
                  }}
                >
                  <option value="">{copy.allBranches}</option>
                  {branches.map((branch) => (
                    <option key={branch.id} value={branch.id}>
                      {orgLocalizedLabel(branch.name, locale) || branch.code}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="provider-filter-department">
                  {copy.departmentFilterLabel}
                </label>
                <select
                  id="provider-filter-department"
                  value={filterDepartmentId}
                  onChange={(event) => {
                    setFilterDepartmentId(event.target.value);
                    setProviderCursor(null);
                  }}
                >
                  <option value="">{copy.allDepartments}</option>
                  {filterDepartments.map((department) => (
                    <option key={department.id} value={department.id}>
                      {orgLocalizedLabel(department.name, locale) ||
                        department.code}
                    </option>
                  ))}
                </select>
              </div>
              {(filterBranchId || filterDepartmentId) && (
                <button
                  type="button"
                  onClick={() => {
                    setFilterBranchId("");
                    setFilterDepartmentId("");
                    setProviderCursor(null);
                  }}
                >
                  {copy.clearFilters}
                </button>
              )}
            </div>
          )}

          {providerPage.results.length === 0 ? (
            <p>{copy.empty}</p>
          ) : (
            <ul className="location-list" aria-label={copy.heading}>
              {providerPage.results.map((item) => (
                <li key={item.id} className="location-card">
                  <div className="location-card-header">
                    <strong>
                      <bdi>{localizedLabel(item.display_name, locale)}</bdi>
                    </strong>
                    <div className="location-badges">
                      {item.membership_id && (
                        <span className="location-badge">
                          {copy.selfLinked}
                        </span>
                      )}
                      <span className="location-badge">
                        {item.is_active ? copy.active : copy.inactive}
                      </span>
                    </div>
                  </div>
                  <div className="registration-actions">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void startEdit(item.id)}
                    >
                      {copy.edit}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}

          {(providerPage.previous || providerPage.next) && (
            <div className="registration-actions">
              {providerPage.previous && (
                <button
                  type="button"
                  onClick={() => setProviderCursor(providerPage.previous)}
                >
                  {copy.previous}
                </button>
              )}
              {providerPage.next && (
                <button
                  type="button"
                  onClick={() => setProviderCursor(providerPage.next)}
                >
                  {copy.next}
                </button>
              )}
            </div>
          )}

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
          {submitError === "conflict" && (
            <p role="alert">{copy.duplicateProvider}</p>
          )}
          {submitError === "limited" && <p role="alert">{copy.limited}</p>}
          {submitError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}
          {notice && <p role="status">{copy[notice]}</p>}

          <form
            onSubmit={(event) => void handleProviderSubmit(event)}
            noValidate
          >
            <div>
              <label htmlFor="provider-name-en">{copy.displayNameEn}</label>
              <input
                id="provider-name-en"
                ref={nameEnInput}
                dir="ltr"
                lang="en"
                value={displayNameEn}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["display_name.en"])}
                aria-describedby={
                  fieldErrors["display_name.en"]
                    ? "provider-name-en-error"
                    : undefined
                }
                onChange={(event) => {
                  setDisplayNameEn(event.target.value);
                  clearFieldError("display_name.en");
                  clearFieldError("display_name.ar");
                }}
              />
              {fieldErrors["display_name.en"] && (
                <p id="provider-name-en-error" className="profile-field-error">
                  {fieldErrors["display_name.en"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="provider-name-ar">{copy.displayNameAr}</label>
              <input
                id="provider-name-ar"
                ref={nameArInput}
                dir="rtl"
                lang="ar"
                value={displayNameAr}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["display_name.ar"])}
                aria-describedby={
                  fieldErrors["display_name.ar"]
                    ? "provider-name-ar-error"
                    : undefined
                }
                onChange={(event) => {
                  setDisplayNameAr(event.target.value);
                  clearFieldError("display_name.ar");
                  clearFieldError("display_name.en");
                }}
              />
              {fieldErrors["display_name.ar"] && (
                <p id="provider-name-ar-error" className="profile-field-error">
                  {fieldErrors["display_name.ar"]}
                </p>
              )}
            </div>

            {!editingId && (
              <label className="location-checkbox">
                <input
                  type="checkbox"
                  checked={linkCurrentMember}
                  disabled={busy}
                  onChange={(event) =>
                    setLinkCurrentMember(event.target.checked)
                  }
                />
                <span>{copy.linkCurrentMember}</span>
              </label>
            )}

            <label className="location-checkbox">
              <input
                type="checkbox"
                checked={isActive}
                disabled={busy}
                onChange={(event) => setIsActive(event.target.checked)}
              />
              <span>{copy.isActive}</span>
            </label>

            <div className="registration-actions">
              <button type="submit" disabled={busy || !!deadline}>
                {busy ? copy.saving : editingId ? copy.save : copy.create}
              </button>
              {editingId && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    resetProviderForm();
                    setNotice(null);
                  }}
                >
                  {copy.cancelEdit}
                </button>
              )}
            </div>
          </form>

          <h3>{copy.assignmentsHeading}</h3>

          {assignNotice && <p role="status">{copy[assignNotice]}</p>}
          {assignError === "missing" && (
            <p role="alert">{copy.assignmentMissingSelection}</p>
          )}
          {assignError === "duplicate" && (
            <p role="alert">{copy.duplicateAssignment}</p>
          )}
          {assignError === "limited" && <p role="alert">{copy.limited}</p>}
          {assignError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}

          {assignmentPage.results.length === 0 ? (
            <p>{copy.emptyAssignments}</p>
          ) : (
            <ul className="location-list" aria-label={copy.assignmentsHeading}>
              {assignmentPage.results.map((assignment) => (
                <li key={assignment.id} className="location-card">
                  <p>
                    <strong>
                      <bdi>
                        {providerMap.get(assignment.provider_id) ??
                          assignment.provider_id}
                      </bdi>
                    </strong>
                    {" — "}
                    <bdi>
                      {serviceMap.get(assignment.service_id) ??
                        assignment.service_id}
                    </bdi>
                    {" @ "}
                    <bdi>
                      {locationMap.get(assignment.location_id) ??
                        assignment.location_id}
                    </bdi>
                  </p>
                  {confirmDeleteId === assignment.id ? (
                    <div className="profile-banner" role="alert">
                      <p>{copy.unassignNotice}</p>
                      <div className="registration-actions">
                        <button
                          type="button"
                          disabled={assignBusy}
                          onClick={() => void handleUnassign(assignment.id)}
                        >
                          {copy.confirmUnassign}
                        </button>
                        <button
                          type="button"
                          disabled={assignBusy}
                          onClick={() => setConfirmDeleteId(null)}
                        >
                          {copy.cancelUnassign}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div className="registration-actions">
                      <button
                        type="button"
                        disabled={assignBusy}
                        onClick={() => setConfirmDeleteId(assignment.id)}
                      >
                        {copy.unassign}
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}

          {(assignmentPage.previous || assignmentPage.next) && (
            <div className="registration-actions">
              {assignmentPage.previous && (
                <button
                  type="button"
                  onClick={() => setAssignmentCursor(assignmentPage.previous)}
                >
                  {copy.previous}
                </button>
              )}
              {assignmentPage.next && (
                <button
                  type="button"
                  onClick={() => setAssignmentCursor(assignmentPage.next)}
                >
                  {copy.next}
                </button>
              )}
            </div>
          )}

          <h4>{copy.assignHeading}</h4>
          <form onSubmit={(event) => void handleAssignSubmit(event)} noValidate>
            <div>
              <label htmlFor="assign-provider">{copy.providerLabel}</label>
              <select
                id="assign-provider"
                value={assignProviderId}
                disabled={assignBusy}
                onChange={(event) => {
                  setAssignProviderId(event.target.value);
                  setAssignError(null);
                  setAssignNotice(null);
                }}
              >
                <option value="">{copy.selectProvider}</option>
                {providerOptions.map((p) => (
                  <option key={p.id} value={p.id}>
                    {localizedLabel(p.display_name, locale) || p.id}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="assign-service">{copy.serviceLabel}</label>
              <select
                id="assign-service"
                value={assignServiceId}
                disabled={assignBusy}
                onChange={(event) => {
                  setAssignServiceId(event.target.value);
                  setAssignError(null);
                  setAssignNotice(null);
                }}
              >
                <option value="">{copy.selectService}</option>
                {services.map((s) => (
                  <option key={s.id} value={s.id}>
                    {localizedLabel(s.name, locale) || s.id}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="assign-location">{copy.locationLabel}</label>
              <select
                id="assign-location"
                value={assignLocationId}
                disabled={assignBusy}
                onChange={(event) => {
                  setAssignLocationId(event.target.value);
                  setAssignError(null);
                  setAssignNotice(null);
                }}
              >
                <option value="">{copy.selectLocation}</option>
                {locations.map((l) => (
                  <option key={l.id} value={l.id}>
                    {localizedLabel(l.name, locale) || l.id}
                  </option>
                ))}
              </select>
            </div>

            <div className="registration-actions">
              <button type="submit" disabled={assignBusy || !!deadline}>
                {assignBusy ? copy.assigning : copy.assign}
              </button>
            </div>
          </form>

          <h3>{copy.deptAssignmentsHeading}</h3>

          {deptStaleConflict && (
            <div className="profile-banner" role="alert">
              <p>{copy.deptStaleConflict}</p>
              <div className="registration-actions">
                <button
                  type="button"
                  onClick={() => {
                    setDeptStaleConflict(false);
                    setRevision((value) => value + 1);
                  }}
                >
                  {copy.reloadDeptAssignments}
                </button>
              </div>
            </div>
          )}

          {deptNotice && <p role="status">{copy[deptNotice]}</p>}
          {deptError === "missing" && (
            <p role="alert">{copy.deptMissingSelection}</p>
          )}
          {deptError === "duplicate" && (
            <p role="alert">{copy.duplicateDeptAssignment}</p>
          )}
          {deptError === "inactive" && (
            <p role="alert">{copy.deptInactiveProvider}</p>
          )}
          {deptError === "invalid_scope" && (
            <p role="alert">{copy.deptInvalidScope}</p>
          )}
          {deptError === "limited" && <p role="alert">{copy.limited}</p>}
          {deptError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}

          {!hasActiveOrgUnits &&
          (!deptAssignmentPage || deptAssignmentPage.results.length === 0) ? (
            <p>{copy.emptyOrgNotice}</p>
          ) : (
            <>
              {!deptAssignmentPage ||
              deptAssignmentPage.results.length === 0 ? (
                <p>{copy.emptyDeptAssignments}</p>
              ) : (
                <ul
                  className="location-list"
                  aria-label={copy.deptAssignmentsHeading}
                >
                  {deptAssignmentPage.results.map((item) => (
                    <li key={item.id} className="location-card">
                      <div className="location-card-header">
                        <p>
                          <strong>
                            <bdi>
                              {providerMap.get(item.provider_id) ??
                                item.provider_id}
                            </bdi>
                          </strong>
                          {" — "}
                          <bdi>
                            {branchMap.get(item.branch_id) ?? item.branch_id}
                          </bdi>
                          {" / "}
                          <bdi>
                            {departmentMap.get(item.department_id) ??
                              item.department_id}
                          </bdi>
                        </p>
                        {item.is_primary && (
                          <div className="location-badges">
                            <span className="location-badge">
                              {copy.primaryBadge}
                            </span>
                          </div>
                        )}
                      </div>

                      {confirmDeleteDeptId === item.id ? (
                        <div className="profile-banner" role="alert">
                          <p>{copy.removeDeptAssignmentNotice}</p>
                          <div className="registration-actions">
                            <button
                              type="button"
                              disabled={deptBusy || !!deadline}
                              onClick={() =>
                                void handleRemoveDeptAssignment(item.id)
                              }
                            >
                              {copy.confirmRemoveDeptAssignment}
                            </button>
                            <button
                              type="button"
                              disabled={deptBusy}
                              onClick={() => setConfirmDeleteDeptId(null)}
                            >
                              {copy.cancelRemoveDeptAssignment}
                            </button>
                          </div>
                        </div>
                      ) : (
                        <div className="registration-actions">
                          <button
                            type="button"
                            disabled={deptBusy || !!deadline}
                            onClick={() =>
                              void handleToggleDeptPrimary(
                                item,
                                !item.is_primary,
                              )
                            }
                          >
                            {item.is_primary
                              ? copy.removePrimary
                              : copy.setPrimary}
                          </button>
                          <button
                            type="button"
                            disabled={deptBusy || !!deadline}
                            onClick={() => setConfirmDeleteDeptId(item.id)}
                          >
                            {copy.removeDeptAssignment}
                          </button>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}

              {deptAssignmentPage &&
                (deptAssignmentPage.previous || deptAssignmentPage.next) && (
                  <div className="registration-actions">
                    {deptAssignmentPage.previous && (
                      <button
                        type="button"
                        onClick={() =>
                          setDeptAssignmentCursor(deptAssignmentPage.previous)
                        }
                      >
                        {copy.previous}
                      </button>
                    )}
                    {deptAssignmentPage.next && (
                      <button
                        type="button"
                        onClick={() =>
                          setDeptAssignmentCursor(deptAssignmentPage.next)
                        }
                      >
                        {copy.next}
                      </button>
                    )}
                  </div>
                )}

              {hasActiveOrgUnits && (
                <>
                  <h4>{copy.deptAssignHeading}</h4>
                  <form
                    onSubmit={(event) => void handleDeptAssignSubmit(event)}
                    noValidate
                  >
                    <div>
                      <label htmlFor="dept-assign-provider">
                        {copy.providerLabel}
                      </label>
                      <select
                        id="dept-assign-provider"
                        value={deptAssignProviderId}
                        disabled={deptBusy}
                        onChange={(event) => {
                          setDeptAssignProviderId(event.target.value);
                          setDeptError(null);
                          setDeptNotice(null);
                        }}
                      >
                        <option value="">{copy.selectProvider}</option>
                        {providerOptions.map((p) => (
                          <option key={p.id} value={p.id}>
                            {localizedLabel(p.display_name, locale) || p.id}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label htmlFor="dept-assign-branch">
                        {copy.branchLabel}
                      </label>
                      <select
                        id="dept-assign-branch"
                        value={deptAssignBranchId}
                        disabled={deptBusy}
                        onChange={(event) => {
                          setDeptAssignBranchId(event.target.value);
                          setDeptAssignDepartmentId("");
                          setDeptError(null);
                          setDeptNotice(null);
                        }}
                      >
                        <option value="">{copy.selectBranch}</option>
                        {branches.map((branch) => (
                          <option key={branch.id} value={branch.id}>
                            {orgLocalizedLabel(branch.name, locale) ||
                              branch.code}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div>
                      <label htmlFor="dept-assign-department">
                        {copy.departmentLabel}
                      </label>
                      <select
                        id="dept-assign-department"
                        value={deptAssignDepartmentId}
                        disabled={deptBusy || !deptAssignBranchId}
                        onChange={(event) => {
                          setDeptAssignDepartmentId(event.target.value);
                          setDeptError(null);
                          setDeptNotice(null);
                        }}
                      >
                        <option value="">{copy.selectDepartment}</option>
                        {assignDepartments.map((department) => (
                          <option key={department.id} value={department.id}>
                            {orgLocalizedLabel(department.name, locale) ||
                              department.code}
                          </option>
                        ))}
                      </select>
                    </div>

                    <label className="location-checkbox">
                      <input
                        type="checkbox"
                        checked={deptAssignPrimary}
                        disabled={deptBusy}
                        onChange={(event) =>
                          setDeptAssignPrimary(event.target.checked)
                        }
                      />
                      <span>{copy.primaryLabel}</span>
                    </label>

                    <div className="registration-actions">
                      <button type="submit" disabled={deptBusy || !!deadline}>
                        {deptBusy ? copy.deptAssigning : copy.deptAssign}
                      </button>
                    </div>
                  </form>
                </>
              )}
            </>
          )}
        </>
      )}
    </section>
  );
}
