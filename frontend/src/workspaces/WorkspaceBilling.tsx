import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { billingMessages, type Locale } from "../i18n/messages";
import {
  BILLING_RECORD_STATUSES,
  BILLING_RECORD_TYPES,
  BillingApiError,
  createBillingRecord,
  extractBillingCursor,
  formatMinorAmount,
  getBillingRecord,
  issueBillingRecord,
  listBillingRecords,
  minorToPlainMajor,
  parseMajorToMinor,
  voidBillingRecord,
  type BillingRecord,
  type BillingRecordCreatePayload,
  type BillingRecordStatus,
  type BillingRecordType,
} from "./billingApi";

type DraftLine = {
  id: string;
  description: string;
  quantity: string;
  unitAmount: string;
};

export type StartCheckoutDetail = {
  billingRecordId: string;
  balanceDueMinor: number;
  currency: string;
  invoiceNumber: string | null;
};

function makeEmptyLine(): DraftLine {
  return {
    id: crypto.randomUUID(),
    description: "",
    quantity: "1",
    unitAmount: "",
  };
}

function formatDateTime(value: string | null, locale: Locale): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat(
    locale === "ar" ? "ar-EG-u-nu-latn" : "en-US",
    {
      dateStyle: "medium",
      timeStyle: "short",
    },
  ).format(parsed);
}

function mapBillingError(
  error: unknown,
  copy: (typeof billingMessages)["en"] | (typeof billingMessages)["ar"],
): string {
  if (error instanceof BillingApiError) {
    if (error.code === "stale_version" || error.code === "precondition_failed")
      return copy.errors.stale;
    if (error.code === "invalid_state_transition")
      return copy.errors.invalidState;
    if (error.code === "rate_limited") return copy.errors.limited;
    if (error.code === "service_unavailable") return copy.errors.unavailable;
    if (error.code === "permission_denied") return copy.errors.denied;
  }
  return copy.errors.failed;
}

export function WorkspaceBilling({
  locale,
  workspace,
  defaultCurrency,
  canWrite = true,
  onStartCheckout,
}: {
  locale: Locale;
  workspace: string;
  defaultCurrency: string;
  canWrite?: boolean;
  onStartCheckout?: (detail: StartCheckoutDetail) => void;
}) {
  const copy = billingMessages[locale];
  const [records, setRecords] = useState<BillingRecord[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [prevCursor, setPrevCursor] = useState<string | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const [filterStatus, setFilterStatus] = useState<"" | BillingRecordStatus>(
    "",
  );
  const [filterType, setFilterType] = useState<"" | BillingRecordType>("");

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);

  const [selected, setSelected] = useState<BillingRecord | null>(null);
  const [selectedEtag, setSelectedEtag] = useState<string | null>(null);

  const [recordType, setRecordType] = useState<BillingRecordType>("invoice");
  const [currency, setCurrency] = useState(defaultCurrency || "EGP");
  const [taxInput, setTaxInput] = useState("0");
  const [discountInput, setDiscountInput] = useState("0");
  const [dueAtInput, setDueAtInput] = useState("");
  const [payableRefId, setPayableRefId] = useState("");
  const [lines, setLines] = useState<DraftLine[]>([makeEmptyLine()]);

  const [pendingCreate, setPendingCreate] = useState<{
    payload: BillingRecordCreatePayload;
    key: string;
  } | null>(null);
  const [pendingIssue, setPendingIssue] = useState<{
    recordId: string;
    etag: string;
    key: string;
  } | null>(null);

  const [voidTarget, setVoidTarget] = useState<{
    record: BillingRecord;
    etag: string;
  } | null>(null);
  const voidDialogRef = useRef<HTMLDialogElement>(null);

  const generation = useRef(0);
  const alive = useRef(true);

  const concealAll = useCallback(() => {
    generation.current += 1;
    setRecords([]);
    setNextCursor(null);
    setPrevCursor(null);
    setSelected(null);
    setSelectedEtag(null);
    setPendingCreate(null);
    setPendingIssue(null);
    setVoidTarget(null);
  }, []);

  const notifyAuthorityLost = useCallback(() => {
    concealAll();
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, [concealAll]);

  useEffect(() => {
    alive.current = true;
    const handleLost = () => concealAll();
    window.addEventListener("workspace-authority-lost", handleLost);
    return () => {
      alive.current = false;
      window.removeEventListener("workspace-authority-lost", handleLost);
    };
  }, [concealAll]);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(
      () => setDeadline(0),
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [deadline]);

  useEffect(() => {
    const dialog = voidDialogRef.current;
    if (!dialog) return;
    if (voidTarget && !dialog.open) dialog.showModal();
    if (!voidTarget && dialog.open) dialog.close();
  }, [voidTarget]);

  useEffect(() => {
    const controller = new AbortController();
    const requestGen = ++generation.current;
    void listBillingRecords(locale, workspace, {
      status: filterStatus || undefined,
      recordType: filterType || undefined,
      cursor,
      limit: 25,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setRecords(page.results);
        setNextCursor(extractBillingCursor(page.next));
        setPrevCursor(extractBillingCursor(page.previous));
        setEntitlementDisabled(false);
        setErrorMsg(null);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setLoading(false);
        if (error instanceof BillingApiError) {
          if (error.code === "entitlement_required") {
            concealAll();
            setEntitlementDisabled(true);
            return;
          }
          if (
            error.status === 401 ||
            error.code === "authentication_required" ||
            error.status === 403 ||
            error.code === "permission_denied" ||
            error.status === 404 ||
            error.code === "not_found"
          ) {
            notifyAuthorityLost();
            return;
          }
          if (error.retryAfter > 0)
            setDeadline(Date.now() + error.retryAfter * 1000);
        }
        setErrorMsg(mapBillingError(error, copy));
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    filterStatus,
    filterType,
    cursor,
    revision,
    concealAll,
    notifyAuthorityLost,
    copy,
  ]);

  const refreshList = useCallback(() => {
    setCursor(null);
    setRevision((v) => v + 1);
  }, []);

  const openDetail = useCallback(
    async (record: BillingRecord) => {
      setErrorMsg(null);
      setNotice(null);
      setSelected(record);
      setSelectedEtag(`"${record.version}"`);
      try {
        const fresh = await getBillingRecord(locale, workspace, record.id);
        if (!alive.current) return;
        setSelected(fresh.record);
        setSelectedEtag(fresh.etag);
      } catch (error) {
        if (!alive.current) return;
        if (error instanceof BillingApiError) {
          if (
            error.status === 401 ||
            error.code === "authentication_required" ||
            error.status === 403 ||
            error.code === "permission_denied" ||
            error.status === 404 ||
            error.code === "not_found"
          ) {
            notifyAuthorityLost();
            return;
          }
        }
        setErrorMsg(mapBillingError(error, copy));
      }
    },
    [locale, workspace, notifyAuthorityLost, copy],
  );

  // Compute live draft preview purely with integer minor units (never float math).
  const draftSubtotalMinor = lines.reduce((sum, line) => {
    const qty = /^\d+$/.test(line.quantity.trim())
      ? Number(line.quantity.trim())
      : 0;
    const unit = parseMajorToMinor(line.unitAmount, currency);
    if (qty < 1 || unit === null) return sum;
    return sum + qty * unit;
  }, 0);
  const draftTaxMinor = parseMajorToMinor(taxInput, currency) ?? 0;
  const draftDiscountMinor = parseMajorToMinor(discountInput, currency) ?? 0;
  const draftTotalMinor =
    draftSubtotalMinor + draftTaxMinor - draftDiscountMinor;

  async function executeCreate(
    payload: BillingRecordCreatePayload,
    key: string,
  ) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setPendingCreate({ payload, key });
    try {
      const result = await createBillingRecord(locale, workspace, payload, key);
      if (!alive.current) return;
      setPendingCreate(null);
      setSelected(result.record);
      setSelectedEtag(result.etag);
      setLines([makeEmptyLine()]);
      setTaxInput("0");
      setDiscountInput("0");
      setDueAtInput("");
      setPayableRefId("");
      setNotice(result.replayed ? copy.replayedNotice : copy.createdNotice);
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (error instanceof BillingApiError) {
        if (error.code === "entitlement_required") {
          concealAll();
          setEntitlementDisabled(true);
          return;
        }
        if (
          error.status === 401 ||
          error.code === "authentication_required" ||
          error.status === 403 ||
          error.code === "permission_denied" ||
          error.status === 404 ||
          error.code === "not_found"
        ) {
          notifyAuthorityLost();
          return;
        }
        if (
          error.code === "rate_limited" ||
          error.code === "service_unavailable"
        ) {
          if (error.retryAfter > 0)
            setDeadline(Date.now() + error.retryAfter * 1000);
          setErrorMsg(mapBillingError(error, copy));
          return;
        }
        setPendingCreate(null);
      } else {
        setPendingCreate(null);
      }
      setErrorMsg(mapBillingError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  function handleCreateSubmit(event: FormEvent) {
    event.preventDefault();
    if (pendingCreate) {
      void executeCreate(pendingCreate.payload, pendingCreate.key);
      return;
    }
    const taxMinor = parseMajorToMinor(taxInput, currency);
    const discountMinor = parseMajorToMinor(discountInput, currency);
    const parsedLines = lines.map((line) => {
      const description = line.description.trim();
      const qtyRaw = line.quantity.trim();
      const quantity = /^\d+$/.test(qtyRaw) ? Number(qtyRaw) : 0;
      const unitAmountMinor = parseMajorToMinor(line.unitAmount, currency);
      return { description, quantity, unitAmountMinor };
    });

    if (
      taxMinor === null ||
      discountMinor === null ||
      parsedLines.length === 0 ||
      parsedLines.some(
        (l) => !l.description || l.quantity < 1 || l.unitAmountMinor === null,
      )
    ) {
      setErrorMsg(copy.invalidForm);
      return;
    }
    const subtotal = parsedLines.reduce(
      (sum, l) => sum + l.quantity * (l.unitAmountMinor as number),
      0,
    );
    if (subtotal + taxMinor - discountMinor <= 0) {
      setErrorMsg(copy.invalidTotal);
      return;
    }

    const payload: BillingRecordCreatePayload = {
      record_type: recordType,
      currency: currency.trim().toUpperCase(),
      tax_minor: taxMinor,
      discount_minor: discountMinor,
      ...(dueAtInput ? { due_at: new Date(dueAtInput).toISOString() } : {}),
      ...(payableRefId.trim()
        ? recordType === "credit_note"
          ? { reference_record_id: payableRefId.trim() }
          : { payable_ref_type: "manual", payable_ref_id: payableRefId.trim() }
        : {}),
      line_items: parsedLines.map((l) => ({
        description: l.description,
        quantity: l.quantity,
        unit_amount_minor: l.unitAmountMinor as number,
      })),
    };
    void executeCreate(payload, crypto.randomUUID());
  }

  async function executeIssue(recordId: string, etag: string, key: string) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setPendingIssue({ recordId, etag, key });
    try {
      const result = await issueBillingRecord(
        locale,
        workspace,
        recordId,
        etag,
        key,
      );
      if (!alive.current) return;
      setPendingIssue(null);
      setSelected(result.record);
      setSelectedEtag(result.etag);
      setNotice(result.replayed ? copy.replayedNotice : copy.issuedNotice);
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (error instanceof BillingApiError) {
        if (error.code === "entitlement_required") {
          concealAll();
          setEntitlementDisabled(true);
          return;
        }
        if (
          error.status === 401 ||
          error.code === "authentication_required" ||
          error.status === 403 ||
          error.code === "permission_denied" ||
          error.status === 404 ||
          error.code === "not_found"
        ) {
          notifyAuthorityLost();
          return;
        }
        if (
          error.code === "rate_limited" ||
          error.code === "service_unavailable"
        ) {
          if (error.retryAfter > 0)
            setDeadline(Date.now() + error.retryAfter * 1000);
          setErrorMsg(mapBillingError(error, copy));
          return;
        }
        setPendingIssue(null);
        if (
          error.code === "stale_version" ||
          error.code === "precondition_failed"
        ) {
          refreshList();
        }
      } else {
        setPendingIssue(null);
      }
      setErrorMsg(mapBillingError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function confirmVoid() {
    if (!voidTarget || busy) return;
    const { record, etag } = voidTarget;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setVoidTarget(null);
    try {
      const result = await voidBillingRecord(
        locale,
        workspace,
        record.id,
        etag,
      );
      if (!alive.current) return;
      setSelected(result.record);
      setSelectedEtag(result.etag);
      setNotice(copy.voidedNotice);
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (error instanceof BillingApiError) {
        if (error.code === "entitlement_required") {
          concealAll();
          setEntitlementDisabled(true);
          return;
        }
        if (
          error.status === 401 ||
          error.code === "authentication_required" ||
          error.status === 403 ||
          error.code === "permission_denied" ||
          error.status === 404 ||
          error.code === "not_found"
        ) {
          notifyAuthorityLost();
          return;
        }
        if (
          error.code === "stale_version" ||
          error.code === "precondition_failed"
        ) {
          refreshList();
        }
      }
      setErrorMsg(mapBillingError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  function prefillCreditNote(source: BillingRecord) {
    setRecordType("credit_note");
    setCurrency(source.currency);
    setTaxInput(minorToPlainMajor(source.tax_minor, source.currency));
    setDiscountInput("0");
    setPayableRefId(source.id);
    setLines(
      source.line_items.length > 0
        ? source.line_items.map((item) => ({
            id: crypto.randomUUID(),
            description: item.description,
            quantity: String(item.quantity),
            unitAmount: minorToPlainMajor(
              item.unit_amount_minor,
              source.currency,
            ),
          }))
        : [makeEmptyLine()],
    );
    setNotice(null);
    setErrorMsg(null);
  }

  function triggerCheckout(record: BillingRecord) {
    const detail: StartCheckoutDetail = {
      billingRecordId: record.id,
      balanceDueMinor: record.balance_due_minor,
      currency: record.currency,
      invoiceNumber: record.invoice_number,
    };
    if (onStartCheckout) onStartCheckout(detail);
    window.dispatchEvent(
      new CustomEvent<StartCheckoutDetail>("billing-start-checkout", {
        detail,
      }),
    );
  }

  return (
    <section
      className="workspace-billing"
      aria-labelledby="workspace-billing-heading"
    >
      <div className="billing-header billing-no-print">
        <div>
          <h2 id="workspace-billing-heading">{copy.heading}</h2>
          <p className="profile-hint">{copy.subheading}</p>
        </div>
        <button type="button" onClick={refreshList} disabled={busy}>
          {copy.reload}
        </button>
      </div>

      {entitlementDisabled ? (
        <div className="billing-panel" role="status">
          <p>{copy.entitlementDisabled}</p>
        </div>
      ) : (
        <>
          {notice && (
            <p className="billing-notice billing-no-print" role="status">
              {notice}
            </p>
          )}
          {errorMsg && (
            <p className="billing-error billing-no-print" role="alert">
              {errorMsg}
            </p>
          )}

          {(pendingCreate || pendingIssue) && !busy && (
            <div className="billing-actions billing-no-print">
              <button
                type="button"
                disabled={!!deadline}
                onClick={() => {
                  if (pendingCreate) {
                    void executeCreate(
                      pendingCreate.payload,
                      pendingCreate.key,
                    );
                  } else if (pendingIssue) {
                    void executeIssue(
                      pendingIssue.recordId,
                      pendingIssue.etag,
                      pendingIssue.key,
                    );
                  }
                }}
              >
                {copy.retry}
              </button>
              <button
                type="button"
                onClick={() => {
                  setPendingCreate(null);
                  setPendingIssue(null);
                  setErrorMsg(null);
                  refreshList();
                }}
              >
                {copy.discard}
              </button>
            </div>
          )}

          {selected && (
            <article
              className="billing-panel billing-printable"
              aria-label={copy.viewDetail}
            >
              <div className="billing-card-header">
                <div>
                  <h3>
                    {copy.types[selected.record_type]}{" "}
                    <bdi>
                      {selected.invoice_number ?? copy.unassignedNumber}
                    </bdi>
                  </h3>
                  <span className="billing-badge" data-status={selected.status}>
                    {copy.statuses[selected.status]}
                  </span>
                </div>
                <div className="billing-actions billing-no-print">
                  <button type="button" onClick={() => window.print()}>
                    {copy.print}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setSelected(null);
                      setSelectedEtag(null);
                    }}
                  >
                    {copy.closeDetail}
                  </button>
                </div>
              </div>

              <dl className="billing-meta-grid">
                <div>
                  <dt>{copy.invoiceNumber}</dt>
                  <dd>
                    <bdi>
                      {selected.invoice_number ?? copy.unassignedNumber}
                    </bdi>
                  </dd>
                </div>
                <div>
                  <dt>{copy.currency}</dt>
                  <dd>{selected.currency}</dd>
                </div>
                <div>
                  <dt>{copy.issuedAt}</dt>
                  <dd>{formatDateTime(selected.issued_at, locale)}</dd>
                </div>
                {selected.voided_at && (
                  <div>
                    <dt>{copy.voidedAt}</dt>
                    <dd>{formatDateTime(selected.voided_at, locale)}</dd>
                  </div>
                )}
              </dl>

              <div className="billing-table-wrap">
                <table className="billing-detail-items">
                  <thead>
                    <tr>
                      <th scope="col">{copy.itemDescription}</th>
                      <th scope="col">{copy.itemQuantity}</th>
                      <th scope="col">{copy.itemUnitAmount}</th>
                      <th scope="col">{copy.total}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selected.line_items.map((item) => (
                      <tr key={item.id}>
                        <td>
                          <bdi>{item.description}</bdi>
                        </td>
                        <td>{item.quantity}</td>
                        <td>
                          <bdi>
                            {formatMinorAmount(
                              item.unit_amount_minor,
                              selected.currency,
                              locale,
                            )}
                          </bdi>
                        </td>
                        <td>
                          <bdi>
                            {formatMinorAmount(
                              item.line_total_minor,
                              selected.currency,
                              locale,
                            )}
                          </bdi>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="billing-totals">
                <div className="billing-total-row">
                  <span>{copy.subtotal}</span>
                  <bdi>
                    {formatMinorAmount(
                      selected.subtotal_minor,
                      selected.currency,
                      locale,
                    )}
                  </bdi>
                </div>
                <div className="billing-total-row">
                  <span>{copy.tax}</span>
                  <bdi>
                    {formatMinorAmount(
                      selected.tax_minor,
                      selected.currency,
                      locale,
                    )}
                  </bdi>
                </div>
                <div className="billing-total-row">
                  <span>{copy.discount}</span>
                  <bdi>
                    {formatMinorAmount(
                      selected.discount_minor,
                      selected.currency,
                      locale,
                    )}
                  </bdi>
                </div>
                <div className="billing-total-row">
                  <strong>{copy.total}</strong>
                  <strong>
                    <bdi>
                      {formatMinorAmount(
                        selected.total_minor,
                        selected.currency,
                        locale,
                      )}
                    </bdi>
                  </strong>
                </div>
                <div className="billing-total-row">
                  <span>{copy.paid}</span>
                  <bdi>
                    {formatMinorAmount(
                      selected.paid_minor,
                      selected.currency,
                      locale,
                    )}
                  </bdi>
                </div>
                {selected.refunded_minor > 0 && (
                  <div className="billing-total-row">
                    <span>{copy.refunded}</span>
                    <bdi>
                      {formatMinorAmount(
                        selected.refunded_minor,
                        selected.currency,
                        locale,
                      )}
                    </bdi>
                  </div>
                )}
                <div className="billing-total-row">
                  <strong>{copy.balanceDue}</strong>
                  <strong>
                    <bdi>
                      {formatMinorAmount(
                        selected.balance_due_minor,
                        selected.currency,
                        locale,
                      )}
                    </bdi>
                  </strong>
                </div>
              </div>

              {canWrite && (
                <div className="billing-actions billing-no-print">
                  {selected.status === "draft" && (
                    <button
                      type="button"
                      className="billing-primary-btn"
                      disabled={busy || !!deadline}
                      onClick={() =>
                        void executeIssue(
                          selected.id,
                          selectedEtag ?? `"${selected.version}"`,
                          pendingIssue?.recordId === selected.id
                            ? pendingIssue.key
                            : crypto.randomUUID(),
                        )
                      }
                    >
                      {copy.issue}
                    </button>
                  )}
                  {(selected.status === "issued" ||
                    selected.status === "partially_paid") &&
                    selected.balance_due_minor > 0 && (
                      <button
                        type="button"
                        className="billing-primary-btn"
                        disabled={busy}
                        onClick={() => triggerCheckout(selected)}
                      >
                        {copy.startCheckout}
                      </button>
                    )}
                  {(selected.status === "issued" ||
                    selected.status === "partially_paid" ||
                    selected.status === "paid") &&
                    selected.record_type !== "credit_note" && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => prefillCreditNote(selected)}
                      >
                        {copy.createCreditNote}
                      </button>
                    )}
                  {(selected.status === "draft" ||
                    selected.status === "issued") &&
                    selected.paid_minor === 0 && (
                      <button
                        type="button"
                        className="billing-danger-btn"
                        disabled={busy}
                        onClick={() =>
                          setVoidTarget({
                            record: selected,
                            etag: selectedEtag ?? `"${selected.version}"`,
                          })
                        }
                      >
                        {copy.void}
                      </button>
                    )}
                </div>
              )}
            </article>
          )}

          <div className="billing-panel billing-no-print">
            <div className="billing-filters">
              <label>
                {copy.filterStatus}
                <select
                  value={filterStatus}
                  onChange={(event) => {
                    setCursor(null);
                    setFilterStatus(
                      event.target.value as "" | BillingRecordStatus,
                    );
                  }}
                >
                  <option value="">{copy.allStatuses}</option>
                  {BILLING_RECORD_STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {copy.statuses[status]}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {copy.filterType}
                <select
                  value={filterType}
                  onChange={(event) => {
                    setCursor(null);
                    setFilterType(event.target.value as "" | BillingRecordType);
                  }}
                >
                  <option value="">{copy.allTypes}</option>
                  {BILLING_RECORD_TYPES.map((type) => (
                    <option key={type} value={type}>
                      {copy.types[type]}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {loading ? (
              <p role="status">{copy.loading}</p>
            ) : records.length === 0 ? (
              <p className="billing-empty">{copy.empty}</p>
            ) : (
              <ul className="billing-list">
                {records.map((record) => (
                  <li key={record.id} className="billing-card">
                    <div className="billing-card-header">
                      <strong>
                        {copy.types[record.record_type]}{" "}
                        <bdi>
                          {record.invoice_number ?? copy.unassignedNumber}
                        </bdi>
                      </strong>
                      <span
                        className="billing-badge"
                        data-status={record.status}
                      >
                        {copy.statuses[record.status]}
                      </span>
                    </div>
                    <dl className="billing-meta-grid">
                      <div>
                        <dt>{copy.total}</dt>
                        <dd className="billing-tabular">
                          <bdi>
                            {formatMinorAmount(
                              record.total_minor,
                              record.currency,
                              locale,
                            )}
                          </bdi>
                        </dd>
                      </div>
                      <div>
                        <dt>{copy.balanceDue}</dt>
                        <dd className="billing-tabular">
                          <bdi>
                            {formatMinorAmount(
                              record.balance_due_minor,
                              record.currency,
                              locale,
                            )}
                          </bdi>
                        </dd>
                      </div>
                    </dl>
                    <div className="billing-actions">
                      <button
                        type="button"
                        onClick={() => void openDetail(record)}
                      >
                        {copy.viewDetail}
                      </button>
                      {canWrite &&
                        (record.status === "issued" ||
                          record.status === "partially_paid") &&
                        record.balance_due_minor > 0 && (
                          <button
                            type="button"
                            className="billing-primary-btn"
                            onClick={() => triggerCheckout(record)}
                          >
                            {copy.startCheckout}
                          </button>
                        )}
                    </div>
                  </li>
                ))}
              </ul>
            )}

            <div className="billing-pagination">
              <button
                type="button"
                disabled={!prevCursor || busy}
                onClick={() => setCursor(prevCursor)}
              >
                {copy.previous}
              </button>
              <button
                type="button"
                disabled={!nextCursor || busy}
                onClick={() => setCursor(nextCursor)}
              >
                {copy.next}
              </button>
            </div>
          </div>

          {canWrite && (
            <form
              className="billing-panel billing-no-print"
              onSubmit={handleCreateSubmit}
              noValidate
            >
              <h3>
                {recordType === "credit_note"
                  ? copy.creditNoteHeading
                  : copy.createHeading}
              </h3>
              <div className="billing-form-grid">
                <label>
                  {copy.recordType}
                  <select
                    value={recordType}
                    disabled={busy || !!pendingCreate}
                    onChange={(event) =>
                      setRecordType(event.target.value as BillingRecordType)
                    }
                  >
                    {BILLING_RECORD_TYPES.map((type) => (
                      <option key={type} value={type}>
                        {copy.types[type]}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {copy.currency}
                  <select
                    value={currency}
                    disabled={busy || !!pendingCreate}
                    onChange={(event) => setCurrency(event.target.value)}
                  >
                    {["EGP", "SAR", "AED", "USD", "KWD", "EUR"].map((code) => (
                      <option key={code} value={code}>
                        {code}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {copy.tax}
                  <input
                    inputMode="decimal"
                    dir="ltr"
                    value={taxInput}
                    disabled={busy || !!pendingCreate}
                    onChange={(event) => setTaxInput(event.target.value)}
                  />
                </label>
                <label>
                  {copy.discount}
                  <input
                    inputMode="decimal"
                    dir="ltr"
                    value={discountInput}
                    disabled={busy || !!pendingCreate}
                    onChange={(event) => setDiscountInput(event.target.value)}
                  />
                </label>
                <label>
                  {copy.dueAt}
                  <input
                    type="date"
                    dir="ltr"
                    value={dueAtInput}
                    disabled={busy || !!pendingCreate}
                    onChange={(event) => setDueAtInput(event.target.value)}
                  />
                </label>
                <label>
                  {copy.payableRefId}
                  <input
                    dir="ltr"
                    value={payableRefId}
                    disabled={busy || !!pendingCreate}
                    onChange={(event) => setPayableRefId(event.target.value)}
                  />
                </label>
              </div>

              <fieldset disabled={busy || !!pendingCreate}>
                <legend>{copy.lineItems}</legend>
                {lines.map((line, index) => (
                  <div key={line.id} className="billing-line-item-row">
                    <label>
                      {copy.itemDescription}
                      <input
                        value={line.description}
                        maxLength={200}
                        onChange={(event) => {
                          const value = event.target.value;
                          setLines((current) =>
                            current.map((item, idx) =>
                              idx === index
                                ? { ...item, description: value }
                                : item,
                            ),
                          );
                        }}
                      />
                    </label>
                    <label>
                      {copy.itemQuantity}
                      <input
                        type="number"
                        min={1}
                        step={1}
                        dir="ltr"
                        value={line.quantity}
                        onChange={(event) => {
                          const value = event.target.value;
                          setLines((current) =>
                            current.map((item, idx) =>
                              idx === index
                                ? { ...item, quantity: value }
                                : item,
                            ),
                          );
                        }}
                      />
                    </label>
                    <label>
                      {copy.itemUnitAmount}
                      <input
                        inputMode="decimal"
                        dir="ltr"
                        placeholder="0.00"
                        value={line.unitAmount}
                        onChange={(event) => {
                          const value = event.target.value;
                          setLines((current) =>
                            current.map((item, idx) =>
                              idx === index
                                ? { ...item, unitAmount: value }
                                : item,
                            ),
                          );
                        }}
                      />
                    </label>
                    {lines.length > 1 && (
                      <button
                        type="button"
                        onClick={() =>
                          setLines((current) =>
                            current.filter((_, idx) => idx !== index),
                          )
                        }
                      >
                        {copy.removeLine}
                      </button>
                    )}
                  </div>
                ))}
                <button
                  type="button"
                  onClick={() =>
                    setLines((current) => [...current, makeEmptyLine()])
                  }
                >
                  {copy.addLine}
                </button>
              </fieldset>

              <div className="billing-totals">
                <div className="billing-total-row">
                  <span>{copy.subtotal}</span>
                  <bdi>
                    {formatMinorAmount(draftSubtotalMinor, currency, locale)}
                  </bdi>
                </div>
                <div className="billing-total-row">
                  <strong>{copy.total}</strong>
                  <strong>
                    <bdi>
                      {formatMinorAmount(draftTotalMinor, currency, locale)}
                    </bdi>
                  </strong>
                </div>
              </div>

              <div className="billing-actions">
                <button
                  type="submit"
                  className="billing-primary-btn"
                  disabled={busy || !!deadline}
                >
                  {busy ? copy.saving : copy.createDraft}
                </button>
              </div>
            </form>
          )}
        </>
      )}

      <dialog
        ref={voidDialogRef}
        onCancel={() => setVoidTarget(null)}
        aria-labelledby="billing-void-dialog-title"
      >
        <h3 id="billing-void-dialog-title">{copy.voidDialogTitle}</h3>
        <p>{copy.voidDialogBody}</p>
        {voidTarget && (
          <p>
            <bdi>
              {voidTarget.record.invoice_number ?? copy.unassignedNumber}
            </bdi>{" "}
            —{" "}
            <bdi>
              {formatMinorAmount(
                voidTarget.record.total_minor,
                voidTarget.record.currency,
                locale,
              )}
            </bdi>
          </p>
        )}
        <div className="billing-dialog-actions">
          <button type="button" onClick={() => setVoidTarget(null)}>
            {copy.cancel}
          </button>
          <button
            type="button"
            className="billing-danger-btn"
            onClick={() => void confirmVoid()}
          >
            {copy.confirmVoid}
          </button>
        </div>
      </dialog>
    </section>
  );
}
