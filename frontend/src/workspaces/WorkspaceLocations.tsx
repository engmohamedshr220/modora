import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  locationMessages,
  organizationMessages,
  settingsMessages,
  type Locale,
} from "../i18n/messages";
import {
  listBranches,
  listDepartments,
  orgLocalizedLabel,
  type BranchRecord,
  type DepartmentRecord,
} from "./organizationApi";
import {
  CatalogError,
  createLocation,
  getLocation,
  listLocations,
  updateLocation,
  type LocalizedText,
  type LocationKind,
  type LocationPage,
  type LocationRecord,
} from "./catalogApi";
import { settingChoices } from "./useWorkspaceSettings";

type FieldName =
  | "name.en"
  | "name.ar"
  | "kind"
  | "time_zone"
  | "address.en"
  | "address.ar"
  | "meeting_instructions.en"
  | "meeting_instructions.ar";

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

export function WorkspaceLocations({
  locale,
  workspace,
  defaultTimeZone = "Africa/Cairo",
}: {
  locale: Locale;
  workspace: string;
  defaultTimeZone?: string;
}) {
  const copy = locationMessages[locale];
  const orgCopy = organizationMessages[locale];
  const tzLabels = settingsMessages[locale].options;

  const [branches, setBranches] = useState<BranchRecord[]>([]);
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);
  const [branchId, setBranchId] = useState("");
  const [departmentId, setDepartmentId] = useState("");

  const [page, setPage] = useState<LocationPage | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingEtag, setEditingEtag] = useState<string | null>(null);
  const [nameEn, setNameEn] = useState("");
  const [nameAr, setNameAr] = useState("");
  const [kind, setKind] = useState<LocationKind>("physical");
  const [timeZone, setTimeZone] = useState(defaultTimeZone);
  const [addressEn, setAddressEn] = useState("");
  const [addressAr, setAddressAr] = useState("");
  const [meetingEn, setMeetingEn] = useState("");
  const [meetingAr, setMeetingAr] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [isPublic, setIsPublic] = useState(true);

  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<"created" | "saved" | null>(null);
  const [staleConflict, setStaleConflict] = useState(false);
  const [submitError, setSubmitError] = useState<
    "validation" | "limited" | "unavailable" | null
  >(null);
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<FieldName, string>>
  >({});

  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const nameEnInput = useRef<HTMLInputElement>(null);
  const nameArInput = useRef<HTMLInputElement>(null);

  const resetForm = useCallback(() => {
    setEditingId(null);
    setEditingEtag(null);
    setNameEn("");
    setNameAr("");
    setKind("physical");
    setTimeZone(defaultTimeZone);
    setAddressEn("");
    setAddressAr("");
    setMeetingEn("");
    setMeetingAr("");
    setIsActive(true);
    setIsPublic(true);
    setBranchId("");
    setDepartmentId("");
    setFieldErrors({});
    setStaleConflict(false);
    setSubmitError(null);
  }, [defaultTimeZone]);

  const applyRecordToForm = useCallback(
    (record: LocationRecord, etag: string) => {
      setEditingId(record.id);
      setEditingEtag(etag);
      setNameEn(record.name.en ?? "");
      setNameAr(record.name.ar ?? "");
      setKind(record.kind);
      setTimeZone(record.time_zone);
      setAddressEn(record.address?.en ?? "");
      setAddressAr(record.address?.ar ?? "");
      setMeetingEn(record.meeting_instructions?.en ?? "");
      setMeetingAr(record.meeting_instructions?.ar ?? "");
      setIsActive(record.is_active);
      setIsPublic(record.is_public);
      setBranchId(record.branch_id ?? "");
      setDepartmentId(record.department_id ?? "");
      setFieldErrors({});
      setStaleConflict(false);
      setSubmitError(null);
      setNotice(null);
    },
    [],
  );

  useEffect(() => {
    const controller = new AbortController();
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
    void listLocations(locale, workspace, { cursor }, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setPage(result);
        setLoadError(false);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (
          error instanceof CatalogError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        setLoadError(true);
        setLoading(false);
      });
    return () => controller.abort();
  }, [locale, workspace, cursor, revision]);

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
      const snapshot = await getLocation(
        locale,
        workspace,
        id,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applyRecordToForm(snapshot.location, snapshot.etag);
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

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;

    setNotice(null);
    setStaleConflict(false);
    setSubmitError(null);

    const namePayload = buildLocalizedPayload(nameEn, nameAr);
    if (Object.keys(namePayload).length === 0) {
      setFieldErrors({
        "name.en": copy.invalidName,
        "name.ar": copy.invalidName,
      });
      setSubmitError("validation");
      if (locale === "ar") nameArInput.current?.focus();
      else nameEnInput.current?.focus();
      return;
    }

    const addressPayload = buildLocalizedPayload(addressEn, addressAr);
    const meetingPayload = buildLocalizedPayload(meetingEn, meetingAr);

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setFieldErrors({});

    try {
      if (editingId && editingEtag) {
        await updateLocation(
          locale,
          workspace,
          editingId,
          {
            name: namePayload,
            kind,
            time_zone: timeZone.trim(),
            address:
              kind === "physical" && Object.keys(addressPayload).length > 0
                ? addressPayload
                : null,
            meeting_instructions:
              kind === "virtual" && Object.keys(meetingPayload).length > 0
                ? meetingPayload
                : null,
            is_active: isActive,
            is_public: isPublic,
            branch_id: branchId || null,
            department_id: branchId ? departmentId || null : null,
          },
          editingEtag,
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetForm();
        setNotice("saved");
      } else {
        await createLocation(
          locale,
          workspace,
          {
            name: namePayload,
            kind,
            time_zone: timeZone.trim(),
            ...(kind === "physical" && Object.keys(addressPayload).length > 0
              ? { address: addressPayload }
              : {}),
            ...(kind === "virtual" && Object.keys(meetingPayload).length > 0
              ? { meeting_instructions: meetingPayload }
              : {}),
            is_active: isActive,
            is_public: isPublic,
            ...(branchId ? { branch_id: branchId } : {}),
            ...(branchId && departmentId
              ? { department_id: departmentId }
              : {}),
            key: crypto.randomUUID(),
          },
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetForm();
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
        if (error.code === "validation_error") {
          const mapped: Partial<Record<FieldName, string>> = {};
          for (const item of error.errors) {
            if (item.field === "name") {
              mapped["name.en"] = item.message || copy.invalidName;
              mapped["name.ar"] = item.message || copy.invalidName;
            } else if (item.field === "address") {
              mapped["address.en"] = item.message || copy.invalidField;
              mapped["address.ar"] = item.message || copy.invalidField;
            } else if (item.field === "meeting_instructions") {
              mapped["meeting_instructions.en"] =
                item.message || copy.invalidField;
              mapped["meeting_instructions.ar"] =
                item.message || copy.invalidField;
            } else if (
              item.field === "name.en" ||
              item.field === "name.ar" ||
              item.field === "kind" ||
              item.field === "time_zone" ||
              item.field === "address.en" ||
              item.field === "address.ar" ||
              item.field === "meeting_instructions.en" ||
              item.field === "meeting_instructions.ar"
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

  const timeZoneOptions = settingChoices.time_zone.includes(timeZone)
    ? settingChoices.time_zone
    : [timeZone, ...settingChoices.time_zone];

  return (
    <section
      className="workspace-locations"
      aria-labelledby="locations-heading"
    >
      <h2 id="locations-heading" tabIndex={-1}>
        {copy.heading}
      </h2>

      {loading && <p role="status">{copy.loading}</p>}

      {!loading && loadError && (
        <div className="profile-banner" role="alert">
          <p>{copy.loadFailed}</p>
          <div className="registration-actions">
            <button type="button" onClick={triggerReloadList}>
              {copy.reload}
            </button>
          </div>
        </div>
      )}

      {!loading && !loadError && page && (
        <>
          {page.results.length === 0 ? (
            <p>{copy.empty}</p>
          ) : (
            <ul className="location-list">
              {page.results.map((item) => (
                <li key={item.id} className="location-card">
                  <div className="location-card-header">
                    <strong>
                      <bdi>{localizedLabel(item.name, locale)}</bdi>
                    </strong>
                    <div className="location-badges">
                      <span className="location-badge">
                        {item.kind === "physical"
                          ? copy.physical
                          : copy.virtual}
                      </span>
                      <span className="location-badge">
                        {item.is_active ? copy.active : copy.inactive}
                      </span>
                      <span className="location-badge">
                        {item.is_public ? copy.publicBadge : copy.privateBadge}
                      </span>
                      {(item.branch_id || item.department_id) && (
                        <span className="location-badge">
                          {(() => {
                            const branch = branches.find(
                              (b) => b.id === item.branch_id,
                            );
                            const dept = departments.find(
                              (d) => d.id === item.department_id,
                            );
                            const bLabel = branch
                              ? orgLocalizedLabel(branch.name, locale) ||
                                branch.code
                              : item.branch_id;
                            if (item.department_id) {
                              const dLabel = dept
                                ? orgLocalizedLabel(dept.name, locale) ||
                                  dept.code
                                : item.department_id;
                              return `${bLabel ?? ""} / ${dLabel}`;
                            }
                            return `${orgCopy.scopeBranch}: ${bLabel}`;
                          })()}
                        </span>
                      )}
                    </div>
                  </div>
                  <p className="profile-hint">
                    <bdi>{tzLabels[item.time_zone] ?? item.time_zone}</bdi>
                  </p>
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

          {(page.previous || page.next) && (
            <div className="registration-actions">
              {page.previous && (
                <button type="button" onClick={() => setCursor(page.previous)}>
                  {copy.previous}
                </button>
              )}
              {page.next && (
                <button type="button" onClick={() => setCursor(page.next)}>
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
          {submitError === "limited" && <p role="alert">{copy.limited}</p>}
          {submitError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}
          {notice && <p role="status">{copy[notice]}</p>}

          <form onSubmit={(event) => void handleSubmit(event)} noValidate>
            <div>
              <label htmlFor="location-name-en">{copy.nameEn}</label>
              <input
                id="location-name-en"
                ref={nameEnInput}
                dir="ltr"
                lang="en"
                value={nameEn}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["name.en"])}
                aria-describedby={
                  fieldErrors["name.en"] ? "location-name-en-error" : undefined
                }
                onChange={(event) => {
                  setNameEn(event.target.value);
                  clearFieldError("name.en");
                  clearFieldError("name.ar");
                }}
              />
              {fieldErrors["name.en"] && (
                <p id="location-name-en-error" className="profile-field-error">
                  {fieldErrors["name.en"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="location-name-ar">{copy.nameAr}</label>
              <input
                id="location-name-ar"
                ref={nameArInput}
                dir="rtl"
                lang="ar"
                value={nameAr}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["name.ar"])}
                aria-describedby={
                  fieldErrors["name.ar"] ? "location-name-ar-error" : undefined
                }
                onChange={(event) => {
                  setNameAr(event.target.value);
                  clearFieldError("name.ar");
                  clearFieldError("name.en");
                }}
              />
              {fieldErrors["name.ar"] && (
                <p id="location-name-ar-error" className="profile-field-error">
                  {fieldErrors["name.ar"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="location-kind">{copy.kind}</label>
              <select
                id="location-kind"
                value={kind}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors.kind)}
                aria-describedby={
                  fieldErrors.kind ? "location-kind-error" : undefined
                }
                onChange={(event) => {
                  setKind(event.target.value as LocationKind);
                  clearFieldError("kind");
                }}
              >
                <option value="physical">{copy.physical}</option>
                <option value="virtual">{copy.virtual}</option>
              </select>
              {fieldErrors.kind && (
                <p id="location-kind-error" className="profile-field-error">
                  {fieldErrors.kind}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="location-time-zone">{copy.timeZone}</label>
              <select
                id="location-time-zone"
                value={timeZone}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors.time_zone)}
                aria-describedby={
                  fieldErrors.time_zone ? "location-time-zone-error" : undefined
                }
                onChange={(event) => {
                  setTimeZone(event.target.value);
                  clearFieldError("time_zone");
                }}
              >
                {timeZoneOptions.map((tz) => (
                  <option key={tz} value={tz}>
                    {tzLabels[tz] ?? tz}
                  </option>
                ))}
              </select>
              {fieldErrors.time_zone && (
                <p
                  id="location-time-zone-error"
                  className="profile-field-error"
                >
                  {fieldErrors.time_zone}
                </p>
              )}
            </div>

            {kind === "physical" ? (
              <>
                <div>
                  <label htmlFor="location-address-en">{copy.addressEn}</label>
                  <textarea
                    id="location-address-en"
                    dir="ltr"
                    lang="en"
                    value={addressEn}
                    disabled={busy}
                    aria-invalid={Boolean(fieldErrors["address.en"])}
                    aria-describedby={
                      fieldErrors["address.en"]
                        ? "location-address-en-error"
                        : undefined
                    }
                    onChange={(event) => {
                      setAddressEn(event.target.value);
                      clearFieldError("address.en");
                    }}
                  />
                  {fieldErrors["address.en"] && (
                    <p
                      id="location-address-en-error"
                      className="profile-field-error"
                    >
                      {fieldErrors["address.en"]}
                    </p>
                  )}
                </div>

                <div>
                  <label htmlFor="location-address-ar">{copy.addressAr}</label>
                  <textarea
                    id="location-address-ar"
                    dir="rtl"
                    lang="ar"
                    value={addressAr}
                    disabled={busy}
                    aria-invalid={Boolean(fieldErrors["address.ar"])}
                    aria-describedby={
                      fieldErrors["address.ar"]
                        ? "location-address-ar-error"
                        : undefined
                    }
                    onChange={(event) => {
                      setAddressAr(event.target.value);
                      clearFieldError("address.ar");
                    }}
                  />
                  {fieldErrors["address.ar"] && (
                    <p
                      id="location-address-ar-error"
                      className="profile-field-error"
                    >
                      {fieldErrors["address.ar"]}
                    </p>
                  )}
                </div>
              </>
            ) : (
              <>
                <div>
                  <label htmlFor="location-meeting-en">{copy.meetingEn}</label>
                  <textarea
                    id="location-meeting-en"
                    dir="ltr"
                    lang="en"
                    value={meetingEn}
                    disabled={busy}
                    aria-invalid={Boolean(
                      fieldErrors["meeting_instructions.en"],
                    )}
                    aria-describedby={
                      fieldErrors["meeting_instructions.en"]
                        ? "location-meeting-en-error"
                        : undefined
                    }
                    onChange={(event) => {
                      setMeetingEn(event.target.value);
                      clearFieldError("meeting_instructions.en");
                    }}
                  />
                  {fieldErrors["meeting_instructions.en"] && (
                    <p
                      id="location-meeting-en-error"
                      className="profile-field-error"
                    >
                      {fieldErrors["meeting_instructions.en"]}
                    </p>
                  )}
                </div>

                <div>
                  <label htmlFor="location-meeting-ar">{copy.meetingAr}</label>
                  <textarea
                    id="location-meeting-ar"
                    dir="rtl"
                    lang="ar"
                    value={meetingAr}
                    disabled={busy}
                    aria-invalid={Boolean(
                      fieldErrors["meeting_instructions.ar"],
                    )}
                    aria-describedby={
                      fieldErrors["meeting_instructions.ar"]
                        ? "location-meeting-ar-error"
                        : undefined
                    }
                    onChange={(event) => {
                      setMeetingAr(event.target.value);
                      clearFieldError("meeting_instructions.ar");
                    }}
                  />
                  {fieldErrors["meeting_instructions.ar"] && (
                    <p
                      id="location-meeting-ar-error"
                      className="profile-field-error"
                    >
                      {fieldErrors["meeting_instructions.ar"]}
                    </p>
                  )}
                </div>
              </>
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

            <label className="location-checkbox">
              <input
                type="checkbox"
                checked={isPublic}
                disabled={busy}
                onChange={(event) => setIsPublic(event.target.checked)}
              />
              <span>{copy.isPublic}</span>
            </label>

            {branches.length > 0 && (
              <>
                <label>
                  {orgCopy.scopeBranch}
                  <select
                    disabled={busy}
                    value={branchId}
                    onChange={(event) => {
                      setBranchId(event.target.value);
                      setDepartmentId("");
                    }}
                  >
                    <option value="">{orgCopy.scopeWorkspaceWide}</option>
                    {branches.map((branch) => (
                      <option key={branch.id} value={branch.id}>
                        {orgLocalizedLabel(branch.name, locale) || branch.code}
                      </option>
                    ))}
                  </select>
                </label>
                {branchId &&
                  departments.some((d) => d.branch_id === branchId) && (
                    <label>
                      {orgCopy.scopeDepartment}
                      <select
                        disabled={busy}
                        value={departmentId}
                        onChange={(event) =>
                          setDepartmentId(event.target.value)
                        }
                      >
                        <option value="">{orgCopy.scopeBranch}</option>
                        {departments
                          .filter((d) => d.branch_id === branchId)
                          .map((dept) => (
                            <option key={dept.id} value={dept.id}>
                              {orgLocalizedLabel(dept.name, locale) ||
                                dept.code}
                            </option>
                          ))}
                      </select>
                    </label>
                  )}
              </>
            )}

            <div className="registration-actions">
              <button type="submit" disabled={busy || !!deadline}>
                {busy ? copy.saving : editingId ? copy.save : copy.create}
              </button>
              {editingId && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    resetForm();
                    setNotice(null);
                  }}
                >
                  {copy.cancelEdit}
                </button>
              )}
            </div>
          </form>
        </>
      )}
    </section>
  );
}
