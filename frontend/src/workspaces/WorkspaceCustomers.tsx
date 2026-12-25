import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { customerMessages, type Locale } from "../i18n/messages";
import {
  createCustomer,
  CustomerError,
  fetchCustomerPolicy,
  getCustomer,
  listCustomers,
  saveCustomerPolicy,
  updateCustomer,
  type CustomerIdentityMode,
  type CustomerPage,
  type CustomerPolicySnapshot,
  type CustomerRecord,
  type MatchField,
} from "./customerApi";

type FieldName = "full_name" | "email" | "phone" | "preferred_locale" | "notes";

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const E164_PATTERN = /^\+[1-9]\d{6,14}$/;

export function WorkspaceCustomers({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = customerMessages[locale];

  const [policySnapshot, setPolicySnapshot] =
    useState<CustomerPolicySnapshot | null>(null);
  const [policyMode, setPolicyMode] =
    useState<CustomerIdentityMode>("reuse_existing");
  const [matchFields, setMatchFields] = useState<MatchField[]>([
    "email",
    "phone",
  ]);
  const [allowGuestBooking, setAllowGuestBooking] = useState(false);
  const [policyBusy, setPolicyBusy] = useState(false);
  const [policySaved, setPolicySaved] = useState(false);
  const [policyStale, setPolicyStale] = useState(false);
  const [policyError, setPolicyError] = useState<
    "conflict" | "limited" | "unavailable" | null
  >(null);
  const [policyTick, setPolicyTick] = useState(0);

  const [page, setPage] = useState<CustomerPage | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState<
    "all" | "active" | "inactive"
  >("all");
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingEtag, setEditingEtag] = useState<string | null>(null);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [preferredLocale, setPreferredLocale] = useState<"" | Locale>("");
  const [notes, setNotes] = useState("");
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

  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const fullNameInput = useRef<HTMLInputElement>(null);

  const applyPolicy = useCallback((snapshot: CustomerPolicySnapshot) => {
    setPolicySnapshot(snapshot);
    setPolicyMode(snapshot.policy.mode);
    setMatchFields(snapshot.policy.match_fields);
    setAllowGuestBooking(snapshot.policy.allow_guest_booking);
    setPolicyStale(false);
    setPolicyError(null);
  }, []);

  const resetCustomerForm = useCallback(() => {
    setEditingId(null);
    setEditingEtag(null);
    setFullName("");
    setEmail("");
    setPhone("");
    setPreferredLocale("");
    setNotes("");
    setIsActive(true);
    setFieldErrors({});
    setStaleConflict(false);
    setSubmitError(null);
  }, []);

  const applyCustomerToForm = useCallback(
    (record: CustomerRecord, etag: string) => {
      setEditingId(record.id);
      setEditingEtag(etag);
      setFullName(record.full_name);
      setEmail(record.email ?? "");
      setPhone(record.phone ?? "");
      setPreferredLocale(record.preferred_locale ?? "");
      setNotes(record.notes);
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
    void fetchCustomerPolicy(locale, workspace, controller.signal)
      .then((snapshot) => {
        if (controller.signal.aborted) return;
        applyPolicy(snapshot);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (
          error instanceof CustomerError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
        }
      });
    return () => controller.abort();
  }, [locale, workspace, policyTick, applyPolicy]);

  useEffect(() => {
    const controller = new AbortController();
    const isActiveParam =
      statusFilter === "all" ? null : statusFilter === "active";
    void listCustomers(
      locale,
      workspace,
      { cursor, q: searchQuery, isActive: isActiveParam },
      controller.signal,
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        setPage(result);
        setLoadError(false);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (
          error instanceof CustomerError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        setLoadError(true);
        setLoading(false);
      });
    return () => controller.abort();
  }, [locale, workspace, cursor, searchQuery, statusFilter, revision]);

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

  function toggleMatchField(field: MatchField) {
    setMatchFields((prev) =>
      prev.includes(field)
        ? prev.filter((item) => item !== field)
        : [...prev, field],
    );
    setPolicySaved(false);
    setPolicyError(null);
  }

  async function handlePolicySubmit(event: FormEvent) {
    event.preventDefault();
    if (policyBusy || deadline) return;

    setPolicySaved(false);
    setPolicyStale(false);
    setPolicyError(null);

    const controller = new AbortController();
    pending.current?.abort();
    pending.current = controller;
    const started = ++generation.current;
    setPolicyBusy(true);

    try {
      const updated = await saveCustomerPolicy(
        locale,
        workspace,
        {
          mode: policyMode,
          match_fields: matchFields,
          allow_guest_booking: allowGuestBooking,
        },
        policySnapshot?.etag ?? null,
        policySnapshot?.policy.version ?? 0,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applyPolicy(updated);
      setPolicySaved(true);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof CustomerError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (
          error.code === "precondition_failed" ||
          error.code === "precondition_required"
        ) {
          setPolicyStale(true);
          return;
        }
        if (error.code === "conflict") {
          setPolicyError("conflict");
          return;
        }
        if (error.code === "rate_limited") {
          setPolicyError("limited");
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          return;
        }
      }
      setPolicyError("unavailable");
    } finally {
      if (started === generation.current) setPolicyBusy(false);
    }
  }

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
      const snapshot = await getCustomer(
        locale,
        workspace,
        id,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applyCustomerToForm(snapshot.customer, snapshot.etag);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (
        error instanceof CustomerError &&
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

  function validateClient(): Partial<Record<FieldName, string>> {
    const errors: Partial<Record<FieldName, string>> = {};
    if (!fullName.trim()) {
      errors.full_name = copy.invalidFullName;
    }
    const trimmedEmail = email.trim();
    if (trimmedEmail && !EMAIL_PATTERN.test(trimmedEmail)) {
      errors.email = copy.invalidEmail;
    }
    const trimmedPhone = phone.trim().replace(/[\s\-()]/g, "");
    if (trimmedPhone && !E164_PATTERN.test(trimmedPhone)) {
      errors.phone = copy.invalidPhone;
    }
    return errors;
  }

  async function handleCustomerSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;

    setNotice(null);
    setStaleConflict(false);
    setSubmitError(null);

    const clientErrors = validateClient();
    if (Object.keys(clientErrors).length > 0) {
      setFieldErrors(clientErrors);
      setSubmitError("validation");
      if (clientErrors.full_name) fullNameInput.current?.focus();
      return;
    }

    const trimmedEmail = email.trim();
    const trimmedPhone = phone.trim().replace(/[\s\-()]/g, "");

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setFieldErrors({});

    try {
      if (editingId && editingEtag) {
        await updateCustomer(
          locale,
          workspace,
          editingId,
          {
            full_name: fullName.trim(),
            email: trimmedEmail || null,
            phone: trimmedPhone || null,
            preferred_locale: preferredLocale || null,
            notes: notes.trim(),
            is_active: isActive,
          },
          editingEtag,
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetCustomerForm();
        setNotice("saved");
      } else {
        await createCustomer(
          locale,
          workspace,
          {
            full_name: fullName.trim(),
            email: trimmedEmail || null,
            phone: trimmedPhone || null,
            preferred_locale: preferredLocale || null,
            notes: notes.trim(),
            is_active: isActive,
            key: crypto.randomUUID(),
          },
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetCustomerForm();
        setNotice("created");
      }
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof CustomerError) {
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
            if (
              item.field === "full_name" ||
              item.field === "email" ||
              item.field === "phone" ||
              item.field === "preferred_locale" ||
              item.field === "notes"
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

  return (
    <section
      className="workspace-customers"
      aria-labelledby="customers-heading"
    >
      <h2 id="customers-heading" tabIndex={-1}>
        {copy.heading}
      </h2>

      <h3>{copy.policyHeading}</h3>
      {policyStale && (
        <div className="profile-banner" role="alert">
          <p>{copy.policyStaleConflict}</p>
          <div className="registration-actions">
            <button
              type="button"
              onClick={() => setPolicyTick((tick) => tick + 1)}
            >
              {copy.reloadPolicy}
            </button>
          </div>
        </div>
      )}
      {policyError === "conflict" && (
        <div className="profile-banner" role="alert">
          <p>{copy.policyConflict}</p>
        </div>
      )}
      {policyError === "limited" && <p role="alert">{copy.limited}</p>}
      {policyError === "unavailable" && <p role="alert">{copy.unavailable}</p>}
      {policySaved && <p role="status">{copy.policySaved}</p>}

      <form onSubmit={(event) => void handlePolicySubmit(event)} noValidate>
        <div>
          <label htmlFor="customer-policy-mode">{copy.modeLabel}</label>
          <select
            id="customer-policy-mode"
            value={policyMode}
            disabled={policyBusy}
            onChange={(event) => {
              setPolicyMode(event.target.value as CustomerIdentityMode);
              setPolicySaved(false);
              setPolicyError(null);
            }}
          >
            <option value="reuse_existing">{copy.modeReuseExisting}</option>
            <option value="allow_distinct">{copy.modeAllowDistinct}</option>
          </select>
        </div>

        <fieldset>
          <legend>{copy.matchFieldsLabel}</legend>
          <label className="location-checkbox">
            <input
              type="checkbox"
              checked={matchFields.includes("email")}
              disabled={policyBusy}
              onChange={() => toggleMatchField("email")}
            />
            <span>{copy.matchEmail}</span>
          </label>
          <label className="location-checkbox">
            <input
              type="checkbox"
              checked={matchFields.includes("phone")}
              disabled={policyBusy}
              onChange={() => toggleMatchField("phone")}
            />
            <span>{copy.matchPhone}</span>
          </label>
        </fieldset>

        <label className="location-checkbox">
          <input
            type="checkbox"
            checked={allowGuestBooking}
            disabled={policyBusy}
            onChange={(event) => {
              setAllowGuestBooking(event.target.checked);
              setPolicySaved(false);
            }}
          />
          <span>{copy.allowGuestBooking}</span>
        </label>

        <div className="registration-actions">
          <button type="submit" disabled={policyBusy || !!deadline}>
            {policyBusy ? copy.saving : copy.savePolicy}
          </button>
        </div>
      </form>

      <h3>{copy.listHeading}</h3>
      <div className="customer-filters">
        <div>
          <label htmlFor="customer-search">{copy.searchLabel}</label>
          <input
            id="customer-search"
            type="search"
            placeholder={copy.searchPlaceholder}
            value={searchQuery}
            onChange={(event) => {
              setCursor(null);
              setSearchQuery(event.target.value);
            }}
          />
        </div>
        <div>
          <label htmlFor="customer-status-filter">
            {copy.statusFilterLabel}
          </label>
          <select
            id="customer-status-filter"
            value={statusFilter}
            onChange={(event) => {
              setCursor(null);
              setStatusFilter(
                event.target.value as "all" | "active" | "inactive",
              );
            }}
          >
            <option value="all">{copy.allStatuses}</option>
            <option value="active">{copy.activeOnly}</option>
            <option value="inactive">{copy.inactiveOnly}</option>
          </select>
        </div>
      </div>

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
            <ul className="location-list" aria-label={copy.listHeading}>
              {page.results.map((item) => (
                <li key={item.id} className="location-card">
                  <div className="location-card-header">
                    <strong>
                      <bdi>{item.full_name}</bdi>
                    </strong>
                    <div className="location-badges">
                      <span className="location-badge">
                        {item.is_active ? copy.active : copy.inactive}
                      </span>
                    </div>
                  </div>
                  {(item.email || item.phone) && (
                    <p className="profile-hint">
                      {item.email && <bdi dir="ltr">{item.email}</bdi>}
                      {item.email && item.phone && " · "}
                      {item.phone && <bdi dir="ltr">{item.phone}</bdi>}
                    </p>
                  )}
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
        </>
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
        <div className="profile-banner" role="alert">
          <p>{copy.duplicateCustomer}</p>
        </div>
      )}
      {submitError === "limited" && <p role="alert">{copy.limited}</p>}
      {submitError === "unavailable" && <p role="alert">{copy.unavailable}</p>}
      {notice && <p role="status">{copy[notice]}</p>}

      <form onSubmit={(event) => void handleCustomerSubmit(event)} noValidate>
        <div>
          <label htmlFor="customer-full-name">{copy.fullName}</label>
          <input
            id="customer-full-name"
            ref={fullNameInput}
            value={fullName}
            disabled={busy}
            aria-invalid={Boolean(fieldErrors.full_name)}
            aria-describedby={
              fieldErrors.full_name ? "customer-full-name-error" : undefined
            }
            onChange={(event) => {
              setFullName(event.target.value);
              clearFieldError("full_name");
            }}
          />
          {fieldErrors.full_name && (
            <p id="customer-full-name-error" className="profile-field-error">
              {fieldErrors.full_name}
            </p>
          )}
        </div>

        <div>
          <label htmlFor="customer-email">{copy.email}</label>
          <input
            id="customer-email"
            type="email"
            dir="ltr"
            value={email}
            disabled={busy}
            aria-invalid={Boolean(fieldErrors.email)}
            aria-describedby={
              fieldErrors.email ? "customer-email-error" : undefined
            }
            onChange={(event) => {
              setEmail(event.target.value);
              clearFieldError("email");
            }}
          />
          {fieldErrors.email && (
            <p id="customer-email-error" className="profile-field-error">
              {fieldErrors.email}
            </p>
          )}
        </div>

        <div>
          <label htmlFor="customer-phone">{copy.phone}</label>
          <input
            id="customer-phone"
            type="tel"
            dir="ltr"
            value={phone}
            disabled={busy}
            aria-invalid={Boolean(fieldErrors.phone)}
            aria-describedby={
              fieldErrors.phone ? "customer-phone-error" : undefined
            }
            onChange={(event) => {
              setPhone(event.target.value);
              clearFieldError("phone");
            }}
          />
          {fieldErrors.phone && (
            <p id="customer-phone-error" className="profile-field-error">
              {fieldErrors.phone}
            </p>
          )}
        </div>

        <div>
          <label htmlFor="customer-locale">{copy.preferredLocale}</label>
          <select
            id="customer-locale"
            value={preferredLocale}
            disabled={busy}
            aria-invalid={Boolean(fieldErrors.preferred_locale)}
            aria-describedby={
              fieldErrors.preferred_locale ? "customer-locale-error" : undefined
            }
            onChange={(event) => {
              setPreferredLocale(event.target.value as "" | Locale);
              clearFieldError("preferred_locale");
            }}
          >
            <option value="">{copy.localeUnset}</option>
            <option value="en">{copy.localeEn}</option>
            <option value="ar">{copy.localeAr}</option>
          </select>
          {fieldErrors.preferred_locale && (
            <p id="customer-locale-error" className="profile-field-error">
              {fieldErrors.preferred_locale}
            </p>
          )}
        </div>

        <div>
          <label htmlFor="customer-notes">{copy.notes}</label>
          <textarea
            id="customer-notes"
            value={notes}
            disabled={busy}
            aria-invalid={Boolean(fieldErrors.notes)}
            aria-describedby={
              fieldErrors.notes ? "customer-notes-error" : undefined
            }
            onChange={(event) => {
              setNotes(event.target.value);
              clearFieldError("notes");
            }}
          />
          {fieldErrors.notes && (
            <p id="customer-notes-error" className="profile-field-error">
              {fieldErrors.notes}
            </p>
          )}
        </div>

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
                resetCustomerForm();
                setNotice(null);
              }}
            >
              {copy.cancelEdit}
            </button>
          )}
        </div>
      </form>
    </section>
  );
}
