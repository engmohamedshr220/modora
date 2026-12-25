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
  createProvider,
  createProviderAssignment,
  deleteProviderAssignment,
  getProvider,
  listLocations,
  listProviderAssignments,
  listProviders,
  listServices,
  updateProvider,
  type LocalizedText,
  type LocationRecord,
  type ProviderAssignmentPage,
  type ProviderPage,
  type ProviderRecord,
  type ServiceRecord,
} from "./catalogApi";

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
  const [assignmentPage, setAssignmentPage] =
    useState<ProviderAssignmentPage | null>(null);
  const [assignmentCursor, setAssignmentCursor] = useState<string | null>(null);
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

  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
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
    void Promise.all([
      listProviders(
        locale,
        workspace,
        { cursor: providerCursor },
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
    ])
      .then(([providersRes, assignmentsRes, servicesRes, locationsRes]) => {
        if (controller.signal.aborted) return;
        setProviderPage(providersRes);
        setAssignmentPage(assignmentsRes);
        setServices(servicesRes.results);
        setLocations(locationsRes.results);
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
  }, [locale, workspace, providerCursor, assignmentCursor, revision]);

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

  const providerMap = new Map(
    (providerPage?.results ?? []).map((p) => [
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
                {providerPage.results.map((p) => (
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
        </>
      )}
    </section>
  );
}
