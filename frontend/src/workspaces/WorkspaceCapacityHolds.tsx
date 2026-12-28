import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { capacityBookingMessages, type Locale } from "../i18n/messages";
import {
  CAPACITY_BOOKING_STATUSES,
  CapacityBookingApiError,
  cancelCapacityBooking,
  capacityBookingLocalizedLabel,
  confirmCapacityBooking,
  createCapacityHold,
  listCapacityBookings,
  type CapacityBookingCreatePayload,
  type CapacityBookingRecord,
  type CapacityBookingStatus,
} from "./capacityBookingApi";
import { listCustomers, type CustomerRecord } from "./customerApi";
import {
  listOccurrences,
  occurrenceLocalizedLabel,
  type OccurrenceRecord,
} from "./occurrenceApi";
import { extractCursorParam } from "./staffApi";

type FieldName =
  "occurrence_id" | "customer_id" | "quantity" | "hold_ttl_minutes";

const MIN_QUANTITY = 1;
const MAX_QUANTITY = 100_000;
const MIN_TTL_MINUTES = 1;
const MAX_TTL_MINUTES = 1440;

function futureTimestamp(seconds: number): number {
  return Date.now() + seconds * 1000;
}

function formatDisplayInstant(iso: string): string {
  if (!iso) return "";
  const match = iso.match(/^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/);
  return match ? `${match[1]} ${match[2]}` : iso;
}

function occurrenceOptionLabel(
  occ: OccurrenceRecord,
  locale: Locale,
  seatsLabel: string,
): string {
  const base =
    occurrenceLocalizedLabel(occ.title, locale) ||
    occurrenceLocalizedLabel(occ.service_name, locale) ||
    occ.id;
  const start = formatDisplayInstant(occ.local_starts_at || occ.starts_at);
  return `${base} · ${start} (${occ.time_zone}) — ${seatsLabel}: ${occ.remaining_capacity}/${occ.total_capacity}`;
}

export function WorkspaceCapacityHolds({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = capacityBookingMessages[locale];

  const [occurrences, setOccurrences] = useState<OccurrenceRecord[]>([]);
  const [customers, setCustomers] = useState<CustomerRecord[]>([]);
  const [holds, setHolds] = useState<CapacityBookingRecord[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [prevCursor, setPrevCursor] = useState<string | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const [filterOccurrenceId, setFilterOccurrenceId] = useState("");
  const [filterStatus, setFilterStatus] = useState<"" | CapacityBookingStatus>(
    "",
  );

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [loadError, setLoadError] = useState(false);

  const [occurrenceId, setOccurrenceId] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [quantity, setQuantity] = useState("1");
  const [holdTtlMinutes, setHoldTtlMinutes] = useState("15");

  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [heldResult, setHeldResult] = useState<CapacityBookingRecord | null>(
    null,
  );
  const [actionNotice, setActionNotice] = useState<
    "confirmedSuccess" | "cancelledSuccess" | null
  >(null);
  const [submitError, setSubmitError] = useState<
    | "validation"
    | "capacity_exhausted"
    | "invalid_state_transition"
    | "stale_conflict"
    | "limited"
    | "unavailable"
    | null
  >(null);
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<FieldName, string>>
  >({});

  const [cancelTarget, setCancelTarget] =
    useState<CapacityBookingRecord | null>(null);
  const cancelDialogRef = useRef<HTMLDialogElement>(null);
  const cancelKeyRef = useRef("");
  const idempotencyKeyRef = useRef<string | null>(null);
  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);

  const notifyAuthorityLost = useCallback(() => {
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, []);

  const refreshOccurrences = useCallback(() => {
    const controller = new AbortController();
    void listOccurrences(locale, workspace, {
      status: "scheduled",
      limit: 100,
      signal: controller.signal,
    })
      .then((page) => {
        if (!controller.signal.aborted) {
          setOccurrences(page.results);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setOccurrences([]);
        }
      });
    return () => controller.abort();
  }, [locale, workspace]);

  // Load supporting scheduled occurrences and active customers only after capacity_booking is confirmed available.
  useEffect(() => {
    if (loading || entitlementDisabled || loadError) return;
    const controller = new AbortController();
    void listOccurrences(locale, workspace, {
      status: "scheduled",
      limit: 100,
      signal: controller.signal,
    })
      .then((page) => {
        if (!controller.signal.aborted) setOccurrences(page.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setOccurrences([]);
      });
    void listCustomers(locale, workspace, { isActive: true }, controller.signal)
      .then((page) => {
        if (!controller.signal.aborted) {
          setCustomers(page.results.filter((cust) => cust.is_active));
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setCustomers([]);
      });
    return () => controller.abort();
  }, [locale, workspace, revision, loading, entitlementDisabled, loadError]);

  // Load capacity holds page.
  useEffect(() => {
    const controller = new AbortController();
    void listCapacityBookings(locale, workspace, {
      occurrenceId: filterOccurrenceId || undefined,
      status: filterStatus || undefined,
      cursor,
      limit: 25,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted) return;
        setHolds(page.results);
        setNextCursor(extractCursorParam(page.next));
        setPrevCursor(extractCursorParam(page.previous));
        setEntitlementDisabled(false);
        setLoadError(false);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (error instanceof CapacityBookingApiError) {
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
    filterOccurrenceId,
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
    setHeldResult(null);
    setActionNotice(null);
    setSubmitError(null);
    idempotencyKeyRef.current = null;
  }

  function triggerReload() {
    setLoading(true);
    setLoadError(false);
    setEntitlementDisabled(false);
    setRevision((value) => value + 1);
  }

  async function runRowAction(
    item: CapacityBookingRecord,
    action: "confirm" | "cancel",
    explicitKey?: string,
  ) {
    if (busy || deadline) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setHeldResult(null);
    setActionNotice(null);
    setSubmitError(null);
    try {
      const fn =
        action === "confirm" ? confirmCapacityBooking : cancelCapacityBooking;
      await fn(locale, workspace, item.id, {
        etag: `"v${item.version}"`,
        idempotencyKey: explicitKey ?? crypto.randomUUID(),
        signal: controller.signal,
      });
      if (started !== generation.current || controller.signal.aborted) return;
      setActionNotice(
        action === "confirm" ? "confirmedSuccess" : "cancelledSuccess",
      );
      setRevision((value) => value + 1);
      window.dispatchEvent(new Event("modora-capacity-updated"));
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof CapacityBookingApiError) {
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
        if (error.code === "precondition_failed") {
          setSubmitError("stale_conflict");
          setRevision((value) => value + 1);
          window.dispatchEvent(new Event("modora-capacity-updated"));
          return;
        }
        if (error.code === "invalid_state_transition") {
          setSubmitError("invalid_state_transition");
          setRevision((value) => value + 1);
          window.dispatchEvent(new Event("modora-capacity-updated"));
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
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  function openCancelDialog(item: CapacityBookingRecord) {
    setCancelTarget(item);
    cancelKeyRef.current = crypto.randomUUID();
    setActionNotice(null);
    setSubmitError(null);
    cancelDialogRef.current?.showModal();
  }

  function closeCancelDialog() {
    cancelDialogRef.current?.close();
    setCancelTarget(null);
  }

  async function confirmCancelDialog() {
    if (!cancelTarget || busy) return;
    const target = cancelTarget;
    const key = cancelKeyRef.current || crypto.randomUUID();
    cancelDialogRef.current?.close();
    setCancelTarget(null);
    await runRowAction(target, "cancel", key);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;

    setHeldResult(null);
    setSubmitError(null);

    const localErrors: Partial<Record<FieldName, string>> = {};
    if (!occurrenceId) {
      localErrors.occurrence_id = copy.invalidOccurrence;
    }
    if (!customerId) {
      localErrors.customer_id = copy.invalidCustomer;
    }
    const parsedQty = Number(quantity);
    if (
      !quantity.trim() ||
      !Number.isInteger(parsedQty) ||
      parsedQty < MIN_QUANTITY ||
      parsedQty > MAX_QUANTITY
    ) {
      localErrors.quantity = copy.invalidQuantity;
    }
    const trimmedTtl = holdTtlMinutes.trim();
    const parsedTtl = trimmedTtl ? Number(trimmedTtl) : undefined;
    if (
      parsedTtl !== undefined &&
      (!Number.isInteger(parsedTtl) ||
        parsedTtl < MIN_TTL_MINUTES ||
        parsedTtl > MAX_TTL_MINUTES)
    ) {
      localErrors.hold_ttl_minutes = copy.invalidTtl;
    }
    if (Object.keys(localErrors).length > 0) {
      setFieldErrors(localErrors);
      setSubmitError("validation");
      return;
    }

    const key = idempotencyKeyRef.current ?? crypto.randomUUID();
    idempotencyKeyRef.current = key;
    const payload: CapacityBookingCreatePayload = {
      occurrence_id: occurrenceId,
      customer_id: customerId,
      quantity: parsedQty,
      ...(parsedTtl !== undefined ? { hold_ttl_minutes: parsedTtl } : {}),
    };

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setFieldErrors({});

    try {
      const result = await createCapacityHold(
        locale,
        workspace,
        payload,
        key,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      idempotencyKeyRef.current = null;
      setHeldResult(result.booking);
      setQuantity("1");
      setHoldTtlMinutes("15");
      setRevision((value) => value + 1);
      window.dispatchEvent(new Event("modora-capacity-updated"));
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof CapacityBookingApiError) {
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
        if (error.code === "capacity_exhausted") {
          idempotencyKeyRef.current = null;
          setSubmitError("capacity_exhausted");
          refreshOccurrences();
          return;
        }
        if (error.code === "invalid_state_transition") {
          idempotencyKeyRef.current = null;
          setSubmitError("invalid_state_transition");
          refreshOccurrences();
          return;
        }
        if (error.code === "validation_error") {
          idempotencyKeyRef.current = null;
          const mapped: Partial<Record<FieldName, string>> = {};
          for (const item of error.errors) {
            if (
              item.field === "occurrence_id" ||
              item.field === "customer_id" ||
              item.field === "quantity" ||
              item.field === "hold_ttl_minutes"
            ) {
              mapped[item.field] = item.message || copy.validationSummary;
            }
          }
          setFieldErrors(mapped);
          setSubmitError("validation");
          return;
        }
        if (error.code === "idempotency_key_reused") {
          idempotencyKeyRef.current = null;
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
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  const hasActiveFilters = Boolean(filterOccurrenceId || filterStatus);

  return (
    <section
      className="workspace-capacity-holds"
      aria-labelledby="capacity-holds-heading"
    >
      <div className="profile-header">
        <h2 id="capacity-holds-heading" tabIndex={-1}>
          {copy.heading}
        </h2>
        {!loading && !entitlementDisabled && (
          <button
            type="button"
            disabled={loading || busy}
            onClick={triggerReload}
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
            <button type="button" onClick={triggerReload}>
              {copy.reload}
            </button>
          </div>
        </div>
      )}

      {!loading && !entitlementDisabled && !loadError && (
        <>
          <div className="registration-actions">
            {occurrences.length > 0 && (
              <label>
                {copy.filterOccurrence}
                <select
                  value={filterOccurrenceId}
                  onChange={(event) => {
                    setFilterOccurrenceId(event.target.value);
                    setCursor(null);
                  }}
                >
                  <option value="">{copy.allOccurrences}</option>
                  {occurrences.map((occ) => (
                    <option key={occ.id} value={occ.id}>
                      {occurrenceLocalizedLabel(occ.title, locale) ||
                        occurrenceLocalizedLabel(occ.service_name, locale)}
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
                  setFilterStatus(
                    event.target.value as "" | CapacityBookingStatus,
                  );
                  setCursor(null);
                }}
              >
                <option value="">{copy.allStatuses}</option>
                {CAPACITY_BOOKING_STATUSES.map((status) => (
                  <option key={status} value={status}>
                    {copy.statuses[status]}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {actionNotice && <p role="status">{copy[actionNotice]}</p>}
          {heldResult && (
            <p role="status">
              {copy.heldSuccess} ({copy.seatsReserved}:{" "}
              <bdi dir="ltr">{heldResult.quantity}</bdi>, {copy.expiresAt}:{" "}
              <time dateTime={heldResult.hold_expires_at} dir="ltr">
                {formatDisplayInstant(heldResult.hold_expires_at)}
              </time>
              )
            </p>
          )}
          {submitError === "stale_conflict" && (
            <p role="alert">{copy.staleConflict}</p>
          )}
          {submitError === "capacity_exhausted" && (
            <p role="alert">{copy.capacityExhausted}</p>
          )}
          {submitError === "invalid_state_transition" && (
            <p role="alert">{copy.invalidStateTransition}</p>
          )}
          {submitError === "limited" && <p role="alert">{copy.rateLimited}</p>}
          {submitError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}
          {submitError === "validation" && (
            <p role="alert">{copy.validationSummary}</p>
          )}

          {holds.length === 0 ? (
            <p>{hasActiveFilters ? copy.emptyFiltered : copy.empty}</p>
          ) : (
            <ul className="location-list" aria-label={copy.heading}>
              {holds.map((item) => {
                const serviceText =
                  capacityBookingLocalizedLabel(item.service_name, locale) ||
                  item.service_id;
                const locationText =
                  capacityBookingLocalizedLabel(item.location_name, locale) ||
                  item.location_id;
                return (
                  <li key={item.id} className="location-card">
                    <div className="location-card-header">
                      <strong>
                        <bdi>{item.customer_name || item.customer_id}</bdi>
                      </strong>
                      <div className="location-badges">
                        <span className="location-badge">
                          {copy.statuses[item.status]}
                        </span>
                        <span className="location-badge">
                          <bdi dir="ltr">{item.occurrence_time_zone}</bdi>
                        </span>
                      </div>
                    </div>
                    <p className="profile-hint">
                      <bdi>{serviceText}</bdi> · <bdi>{locationText}</bdi>
                    </p>
                    <p className="profile-hint">
                      <time dateTime={item.occurrence_starts_at} dir="ltr">
                        {formatDisplayInstant(
                          item.occurrence_local_starts_at ||
                            item.occurrence_starts_at,
                        )}
                      </time>
                    </p>
                    <p className="profile-hint">
                      {copy.seatsReserved}: <bdi dir="ltr">{item.quantity}</bdi>{" "}
                      · {copy.seatsRemaining}:{" "}
                      <bdi dir="ltr">
                        {item.occurrence_remaining_capacity} /{" "}
                        {item.occurrence_total_capacity}
                      </bdi>
                    </p>
                    <p className="profile-hint">
                      {copy.expiresAt}:{" "}
                      <time dateTime={item.hold_expires_at} dir="ltr">
                        {formatDisplayInstant(item.hold_expires_at)}
                      </time>
                    </p>
                    {item.confirmed_at && (
                      <p className="profile-hint">
                        {copy.confirmedAt}:{" "}
                        <time dateTime={item.confirmed_at} dir="ltr">
                          {formatDisplayInstant(item.confirmed_at)}
                        </time>
                      </p>
                    )}
                    {item.cancelled_at && (
                      <p className="profile-hint">
                        {copy.cancelledAt}:{" "}
                        <time dateTime={item.cancelled_at} dir="ltr">
                          {formatDisplayInstant(item.cancelled_at)}
                        </time>
                      </p>
                    )}
                    {item.expired_at && (
                      <p className="profile-hint">
                        {copy.expiredAt}:{" "}
                        <time dateTime={item.expired_at} dir="ltr">
                          {formatDisplayInstant(item.expired_at)}
                        </time>
                      </p>
                    )}
                    {item.status === "held" && (
                      <div className="registration-actions">
                        <button
                          type="button"
                          disabled={busy || Boolean(deadline)}
                          onClick={() => void runRowAction(item, "confirm")}
                        >
                          {copy.confirmAction}
                        </button>
                        <button
                          type="button"
                          disabled={busy || Boolean(deadline)}
                          onClick={() => void runRowAction(item, "cancel")}
                        >
                          {copy.releaseAction}
                        </button>
                      </div>
                    )}
                    {item.status === "confirmed" && (
                      <div className="registration-actions">
                        <button
                          type="button"
                          disabled={busy || Boolean(deadline)}
                          onClick={() => openCancelDialog(item)}
                        >
                          {copy.cancelBookingAction}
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

          <h3>{copy.createHeading}</h3>

          {occurrences.length === 0 ? (
            <p className="profile-hint">{copy.noScheduledOccurrences}</p>
          ) : customers.length === 0 ? (
            <p className="profile-hint">{copy.noActiveCustomers}</p>
          ) : (
            <form onSubmit={(event) => void handleSubmit(event)} noValidate>
              <div>
                <label htmlFor="hold-occurrence">{copy.occurrence}</label>
                <select
                  id="hold-occurrence"
                  value={occurrenceId}
                  disabled={busy}
                  aria-invalid={Boolean(fieldErrors.occurrence_id)}
                  aria-describedby={
                    fieldErrors.occurrence_id
                      ? "hold-occurrence-error"
                      : undefined
                  }
                  onChange={(event) => {
                    setOccurrenceId(event.target.value);
                    clearFieldError("occurrence_id");
                  }}
                >
                  <option value="">{copy.selectOccurrence}</option>
                  {occurrences.map((occ) => (
                    <option key={occ.id} value={occ.id}>
                      {occurrenceOptionLabel(occ, locale, copy.seatsRemaining)}
                    </option>
                  ))}
                </select>
                {fieldErrors.occurrence_id && (
                  <p id="hold-occurrence-error" className="profile-field-error">
                    {fieldErrors.occurrence_id}
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="hold-customer">{copy.customer}</label>
                <select
                  id="hold-customer"
                  value={customerId}
                  disabled={busy}
                  aria-invalid={Boolean(fieldErrors.customer_id)}
                  aria-describedby={
                    fieldErrors.customer_id ? "hold-customer-error" : undefined
                  }
                  onChange={(event) => {
                    setCustomerId(event.target.value);
                    clearFieldError("customer_id");
                  }}
                >
                  <option value="">{copy.selectCustomer}</option>
                  {customers.map((cust) => (
                    <option key={cust.id} value={cust.id}>
                      {cust.full_name}
                    </option>
                  ))}
                </select>
                {fieldErrors.customer_id && (
                  <p id="hold-customer-error" className="profile-field-error">
                    {fieldErrors.customer_id}
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="hold-quantity">{copy.quantity}</label>
                <input
                  id="hold-quantity"
                  type="number"
                  min={MIN_QUANTITY}
                  max={MAX_QUANTITY}
                  step={1}
                  dir="ltr"
                  value={quantity}
                  disabled={busy}
                  aria-invalid={Boolean(fieldErrors.quantity)}
                  aria-describedby={
                    fieldErrors.quantity ? "hold-quantity-error" : undefined
                  }
                  onChange={(event) => {
                    setQuantity(event.target.value);
                    clearFieldError("quantity");
                  }}
                />
                {fieldErrors.quantity && (
                  <p id="hold-quantity-error" className="profile-field-error">
                    {fieldErrors.quantity}
                  </p>
                )}
              </div>

              <div>
                <label htmlFor="hold-ttl">{copy.holdTtlMinutes}</label>
                <input
                  id="hold-ttl"
                  type="number"
                  min={MIN_TTL_MINUTES}
                  max={MAX_TTL_MINUTES}
                  step={1}
                  dir="ltr"
                  value={holdTtlMinutes}
                  disabled={busy}
                  aria-invalid={Boolean(fieldErrors.hold_ttl_minutes)}
                  aria-describedby={
                    fieldErrors.hold_ttl_minutes
                      ? "hold-ttl-error"
                      : "hold-ttl-hint"
                  }
                  onChange={(event) => {
                    setHoldTtlMinutes(event.target.value);
                    clearFieldError("hold_ttl_minutes");
                  }}
                />
                <p id="hold-ttl-hint" className="profile-hint">
                  {copy.holdTtlHint}
                </p>
                {fieldErrors.hold_ttl_minutes && (
                  <p id="hold-ttl-error" className="profile-field-error">
                    {fieldErrors.hold_ttl_minutes}
                  </p>
                )}
              </div>

              <div className="registration-actions">
                <button type="submit" disabled={busy || Boolean(deadline)}>
                  {busy
                    ? copy.submitting
                    : submitError === "unavailable" || submitError === "limited"
                      ? copy.retry
                      : copy.submit}
                </button>
              </div>
            </form>
          )}

          <dialog
            ref={cancelDialogRef}
            aria-labelledby="capacity-booking-cancel-title"
            aria-describedby="capacity-booking-cancel-description"
            onCancel={() => setCancelTarget(null)}
          >
            <h2 id="capacity-booking-cancel-title">
              {copy.confirmCancelTitle}
            </h2>
            <p id="capacity-booking-cancel-description">
              {copy.confirmCancelBody}
              {cancelTarget && (
                <>
                  {" "}
                  <strong>
                    <bdi>{cancelTarget.customer_name}</bdi>
                  </strong>
                </>
              )}
            </p>
            <div className="registration-actions">
              <button type="button" onClick={closeCancelDialog}>
                {copy.dismiss}
              </button>
              <button type="button" onClick={() => void confirmCancelDialog()}>
                {copy.confirmCancel}
              </button>
            </div>
          </dialog>
        </>
      )}
    </section>
  );
}
