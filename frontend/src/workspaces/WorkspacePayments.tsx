import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { paymentsMessages, type Locale } from "../i18n/messages";
import { formatMinorAmount, parseMajorToMinor } from "./billingApi";
import type { StartCheckoutDetail } from "./WorkspaceBilling";
import {
  createPaymentGateway,
  createPaymentRefund,
  extractPaymentsCursor,
  initiatePaymentCheckout,
  listPaymentAttempts,
  listPaymentGateways,
  listPaymentRefunds,
  PAYMENT_ATTEMPT_STATUSES,
  PAYMENT_PROVIDERS,
  PaymentsApiError,
  reconcilePaymentAttempt,
  reconcilePaymentRefund,
  RECONCILIATION_STATUSES,
  REFUND_REASON_CODES,
  RESOLUTION_CODES,
  resolvePaymentReconciliation,
  updatePaymentGateway,
  type MerchantGatewayConfig,
  type PaymentAttempt,
  type PaymentAttemptStatus,
  type PaymentProvider,
  type PaymentProviderCatalogEntry,
  type ReconciliationStatus,
  type RefundReasonCode,
  type RefundRecord,
  type ResolutionCode,
} from "./paymentsApi";

function mapPaymentsError(
  error: unknown,
  copy: (typeof paymentsMessages)["en"] | (typeof paymentsMessages)["ar"],
): string {
  if (error instanceof PaymentsApiError) {
    if (error.code === "gateway_contract_unverified")
      return copy.errors.unverified;
    if (error.code === "sandbox_gateway_disabled")
      return copy.errors.sandboxDisabled;
    if (error.code === "reconciliation_required")
      return copy.errors.reconciliationRequired;
    if (error.code === "refund_limit_exceeded")
      return copy.errors.refundLimitExceeded;
    if (error.code === "stale_version" || error.code === "precondition_failed")
      return copy.errors.stale;
    if (error.code === "invalid_state_transition")
      return copy.errors.invalidState;
    if (error.code === "rate_limited") return copy.errors.limited;
    if (error.code === "service_unavailable") return copy.errors.unavailable;
    if (error.code === "permission_denied" || error.code === "forbidden")
      return copy.errors.denied;
  }
  return copy.errors.failed;
}

export function WorkspacePayments({
  locale,
  workspace,
  defaultCurrency,
  canWrite = true,
  canConfigureGateways = false,
  canRefund = false,
  checkoutDraft,
}: {
  locale: Locale;
  workspace: string;
  defaultCurrency: string;
  canWrite?: boolean;
  canConfigureGateways?: boolean;
  canRefund?: boolean;
  checkoutDraft?: StartCheckoutDetail | null;
}) {
  const copy = paymentsMessages[locale];

  const [providers, setProviders] = useState<PaymentProviderCatalogEntry[]>([]);
  const [gateways, setGateways] = useState<MerchantGatewayConfig[]>([]);
  const [attempts, setAttempts] = useState<PaymentAttempt[]>([]);
  const [attemptsNext, setAttemptsNext] = useState<string | null>(null);
  const [attemptsPrev, setAttemptsPrev] = useState<string | null>(null);
  const [attemptsCursor, setAttemptsCursor] = useState<string | null>(null);

  const [refunds, setRefunds] = useState<RefundRecord[]>([]);
  const [refundsNext, setRefundsNext] = useState<string | null>(null);
  const [refundsPrev, setRefundsPrev] = useState<string | null>(null);
  const [refundsCursor, setRefundsCursor] = useState<string | null>(null);

  const [filterStatus, setFilterStatus] = useState<"" | PaymentAttemptStatus>(
    "",
  );
  const [filterRecon, setFilterRecon] = useState<"" | ReconciliationStatus>("");

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [revision, setRevision] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);

  // Gateway creation state (secrets cleared immediately after save)
  const [gwProvider, setGwProvider] = useState<PaymentProvider>("sandbox");
  const [gwMerchantRef, setGwMerchantRef] = useState("");
  const [gwLabel, setGwLabel] = useState("");
  const [gwApiKey, setGwApiKey] = useState("");
  const [gwWebhookSecret, setGwWebhookSecret] = useState("");
  const [gwIsDefault, setGwIsDefault] = useState(true);

  // Checkout state
  const [prevCheckoutDraft, setPrevCheckoutDraft] = useState<
    StartCheckoutDetail | null | undefined
  >(checkoutDraft);
  const [checkoutBillingId, setCheckoutBillingId] = useState(
    checkoutDraft?.billingRecordId ?? "",
  );
  const [checkoutGatewayId, setCheckoutGatewayId] = useState("");
  const [checkoutAmount, setCheckoutAmount] = useState("");
  const [checkoutCurrency, setCheckoutCurrency] = useState(
    checkoutDraft?.currency || defaultCurrency || "EGP",
  );
  if (checkoutDraft !== prevCheckoutDraft) {
    setPrevCheckoutDraft(checkoutDraft);
    if (checkoutDraft) {
      setCheckoutBillingId(checkoutDraft.billingRecordId);
      setCheckoutCurrency(checkoutDraft.currency);
      setCheckoutAmount("");
    }
  }
  const [lastCheckout, setLastCheckout] = useState<PaymentAttempt | null>(null);
  const checkoutKeyRef = useRef<{ fingerprint: string; key: string } | null>(
    null,
  );

  // Reconciliation resolution codes per attempt ID
  const [resolutionCodes, setResolutionCodes] = useState<
    Record<string, ResolutionCode>
  >({});

  // Refund dialog state
  const [refundTarget, setRefundTarget] = useState<PaymentAttempt | null>(null);
  const [refundRemainingMinor, setRefundRemainingMinor] = useState(0);
  const [refundAmountInput, setRefundAmountInput] = useState("");
  const [refundReason, setRefundReason] =
    useState<RefundReasonCode>("customer_request");
  const refundDialogRef = useRef<HTMLDialogElement>(null);
  const refundKeyRef = useRef<{ fingerprint: string; key: string } | null>(
    null,
  );

  const generation = useRef(0);
  const alive = useRef(true);

  const concealAll = useCallback(() => {
    generation.current += 1;
    setProviders([]);
    setGateways([]);
    setAttempts([]);
    setRefunds([]);
    setLastCheckout(null);
    setRefundTarget(null);
    setGwApiKey("");
    setGwWebhookSecret("");
    checkoutKeyRef.current = null;
    refundKeyRef.current = null;
  }, []);

  const notifyAuthorityLost = useCallback(() => {
    concealAll();
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, [concealAll]);

  useEffect(() => {
    alive.current = true;
    const onLost = () => concealAll();
    const onCheckout = (event: Event) => {
      const detail = (event as CustomEvent<StartCheckoutDetail>).detail;
      if (!detail) return;
      setCheckoutBillingId(detail.billingRecordId);
      setCheckoutCurrency(detail.currency);
      setCheckoutAmount("");
      setErrorMsg(null);
      setNotice(null);
    };
    window.addEventListener("workspace-authority-lost", onLost);
    window.addEventListener("billing-start-checkout", onCheckout);
    return () => {
      alive.current = false;
      window.removeEventListener("workspace-authority-lost", onLost);
      window.removeEventListener("billing-start-checkout", onCheckout);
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
    const dialog = refundDialogRef.current;
    if (!dialog) return;
    if (refundTarget && !dialog.open) dialog.showModal();
    if (!refundTarget && dialog.open) dialog.close();
  }, [refundTarget]);

  const handleFatal = useCallback(
    (error: unknown, isRead = false): boolean => {
      if (error instanceof PaymentsApiError) {
        if (error.code === "entitlement_required") {
          concealAll();
          setEntitlementDisabled(true);
          return true;
        }
        if (
          error.status === 401 ||
          error.code === "authentication_required" ||
          error.code === "permission_denied" ||
          error.code === "forbidden" ||
          (isRead && (error.status === 404 || error.code === "not_found"))
        ) {
          notifyAuthorityLost();
          return true;
        }
        if (error.retryAfter > 0)
          setDeadline(Date.now() + error.retryAfter * 1000);
      }
      return false;
    },
    [concealAll, notifyAuthorityLost],
  );

  useEffect(() => {
    const controller = new AbortController();
    const requestGen = ++generation.current;
    void Promise.all([
      listPaymentGateways(locale, workspace, controller.signal),
      listPaymentAttempts(locale, workspace, {
        status: filterStatus || undefined,
        reconciliationStatus: filterRecon || undefined,
        cursor: attemptsCursor,
        limit: 25,
        signal: controller.signal,
      }),
      listPaymentRefunds(locale, workspace, {
        cursor: refundsCursor,
        limit: 25,
        signal: controller.signal,
      }),
    ])
      .then(([gwSnap, attemptPage, refundPage]) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setProviders(gwSnap.providers);
        setGateways(gwSnap.items);
        setAttempts(attemptPage.results);
        setAttemptsNext(extractPaymentsCursor(attemptPage.next));
        setAttemptsPrev(extractPaymentsCursor(attemptPage.previous));
        setRefunds(refundPage.results);
        setRefundsNext(extractPaymentsCursor(refundPage.next));
        setRefundsPrev(extractPaymentsCursor(refundPage.previous));
        setEntitlementDisabled(false);
        setErrorMsg(null);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setLoading(false);
        if (!handleFatal(error, true))
          setErrorMsg(mapPaymentsError(error, copy));
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    filterStatus,
    filterRecon,
    attemptsCursor,
    refundsCursor,
    revision,
    handleFatal,
    copy,
  ]);

  const refresh = useCallback(() => {
    setAttemptsCursor(null);
    setRefundsCursor(null);
    setRevision((v) => v + 1);
  }, []);

  async function handleGatewayCreate(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;
    if (
      !gwLabel.trim() ||
      !gwMerchantRef.trim() ||
      !gwApiKey.trim() ||
      !gwWebhookSecret.trim()
    ) {
      setErrorMsg(copy.invalidGatewayForm);
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      await createPaymentGateway(locale, workspace, {
        provider: gwProvider,
        merchant_ref: gwMerchantRef.trim(),
        label: gwLabel.trim(),
        credentials: { api_key: gwApiKey.trim() },
        webhook_secret: gwWebhookSecret.trim(),
        is_default: gwIsDefault,
      });
      if (!alive.current) return;
      // Clear secret fields immediately; plaintext secrets are never shown after save.
      setGwApiKey("");
      setGwWebhookSecret("");
      setGwMerchantRef("");
      setGwLabel("");
      setNotice(copy.gatewaySaved);
      refresh();
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error)) setErrorMsg(mapPaymentsError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleToggleGateway(
    config: MerchantGatewayConfig,
    patch: { is_active?: boolean; is_default?: boolean },
  ) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      await updatePaymentGateway(
        locale,
        workspace,
        config.id,
        patch,
        config.version,
      );
      if (!alive.current) return;
      setNotice(copy.gatewayUpdated);
      refresh();
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error)) setErrorMsg(mapPaymentsError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleInitiateCheckout(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;
    const billingId = checkoutBillingId.trim();
    if (!billingId) {
      setErrorMsg(copy.errors.failed);
      return;
    }
    let amountMinor: number | undefined;
    if (checkoutAmount.trim()) {
      const parsed = parseMajorToMinor(checkoutAmount, checkoutCurrency);
      if (parsed === null || parsed <= 0) {
        setErrorMsg(copy.invalidAmount);
        return;
      }
      amountMinor = parsed;
    }
    const fingerprint = JSON.stringify([
      billingId,
      checkoutGatewayId,
      amountMinor ?? null,
    ]);
    const key =
      checkoutKeyRef.current?.fingerprint === fingerprint
        ? checkoutKeyRef.current.key
        : crypto.randomUUID();
    checkoutKeyRef.current = { fingerprint, key };

    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const result = await initiatePaymentCheckout(
        locale,
        workspace,
        {
          billing_record_id: billingId,
          ...(checkoutGatewayId
            ? { gateway_config_id: checkoutGatewayId }
            : {}),
          ...(amountMinor !== undefined ? { amount_minor: amountMinor } : {}),
        },
        key,
      );
      if (!alive.current) return;
      checkoutKeyRef.current = null;
      setLastCheckout(result.attempt);
      setNotice(
        result.replayed
          ? copy.replayedNotice
          : `${copy.checkoutCreated} ${result.attempt.internal_reference}`,
      );
      refresh();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof PaymentsApiError &&
        (error.code === "rate_limited" || error.code === "service_unavailable")
      ) {
        if (error.retryAfter > 0)
          setDeadline(Date.now() + error.retryAfter * 1000);
        setErrorMsg(mapPaymentsError(error, copy));
        return;
      }
      checkoutKeyRef.current = null;
      if (!handleFatal(error)) setErrorMsg(mapPaymentsError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleReconcile(attempt: PaymentAttempt) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      await reconcilePaymentAttempt(locale, workspace, attempt.id);
      if (!alive.current) return;
      setNotice(copy.reconciledNotice);
      refresh();
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error)) setErrorMsg(mapPaymentsError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleRefundReconciliation(refund: RefundRecord) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const updated = await reconcilePaymentRefund(
        locale,
        workspace,
        refund.id,
      );
      if (!alive.current) return;
      setNotice(copy.refundStatuses[updated.status]);
      refresh();
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error)) setErrorMsg(mapPaymentsError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleResolveReconciliation(attempt: PaymentAttempt) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      await resolvePaymentReconciliation(
        locale,
        workspace,
        attempt.id,
        attempt.version,
        resolutionCodes[attempt.id] ?? "other",
      );
      if (!alive.current) return;
      setNotice(copy.resolvedNotice);
      refresh();
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error)) setErrorMsg(mapPaymentsError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function openRefundDialog(attempt: PaymentAttempt) {
    setErrorMsg(null);
    setNotice(null);
    setRefundAmountInput("");
    setRefundReason("customer_request");
    // Compute remaining refundable strictly using integer math from authoritative refunds.
    const localReserved = refunds
      .filter(
        (r) =>
          r.payment_attempt_id === attempt.id &&
          (r.status === "pending" ||
            r.status === "succeeded" ||
            r.status === "unknown"),
      )
      .reduce((sum, r) => sum + r.amount_minor, 0);
    setRefundRemainingMinor(Math.max(0, attempt.amount_minor - localReserved));
    setRefundTarget(attempt);
    try {
      const page = await listPaymentRefunds(locale, workspace, {
        paymentAttemptId: attempt.id,
        limit: 100,
      });
      if (!alive.current) return;
      const reserved = page.results
        .filter(
          (r) =>
            r.status === "pending" ||
            r.status === "succeeded" ||
            r.status === "unknown",
        )
        .reduce((sum, r) => sum + r.amount_minor, 0);
      setRefundRemainingMinor(Math.max(0, attempt.amount_minor - reserved));
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error, true)) setErrorMsg(mapPaymentsError(error, copy));
    }
  }

  async function confirmRefund() {
    if (!refundTarget || busy || deadline) return;
    const attempt = refundTarget;
    let amountMinor: number | undefined;
    if (refundAmountInput.trim()) {
      const parsed = parseMajorToMinor(refundAmountInput, attempt.currency);
      if (parsed === null || parsed <= 0) {
        setErrorMsg(copy.invalidAmount);
        return;
      }
      if (parsed > refundRemainingMinor) {
        setErrorMsg(copy.errors.refundLimitExceeded);
        return;
      }
      amountMinor = parsed;
    }
    const fingerprint = JSON.stringify([
      attempt.id,
      amountMinor ?? null,
      refundReason,
    ]);
    const key =
      refundKeyRef.current?.fingerprint === fingerprint
        ? refundKeyRef.current.key
        : crypto.randomUUID();
    refundKeyRef.current = { fingerprint, key };

    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const result = await createPaymentRefund(
        locale,
        workspace,
        attempt.id,
        {
          ...(amountMinor !== undefined ? { amount_minor: amountMinor } : {}),
          reason_code: refundReason,
        },
        key,
      );
      if (!alive.current) return;
      refundKeyRef.current = null;
      setRefundTarget(null);
      setNotice(result.replayed ? copy.replayedNotice : copy.refundCreated);
      refresh();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof PaymentsApiError &&
        (error.code === "rate_limited" || error.code === "service_unavailable")
      ) {
        if (error.retryAfter > 0)
          setDeadline(Date.now() + error.retryAfter * 1000);
        setErrorMsg(mapPaymentsError(error, copy));
        return;
      }
      refundKeyRef.current = null;
      setRefundTarget(null);
      if (!handleFatal(error)) setErrorMsg(mapPaymentsError(error, copy));
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  return (
    <section
      className="workspace-payments"
      aria-labelledby="workspace-payments-heading"
    >
      <div className="payments-header">
        <div>
          <h2 id="workspace-payments-heading">{copy.heading}</h2>
          <p className="profile-hint">{copy.subheading}</p>
        </div>
        <button type="button" onClick={refresh} disabled={busy}>
          {copy.reload}
        </button>
      </div>

      {entitlementDisabled ? (
        <div className="payments-panel" role="status">
          <p>{copy.entitlementDisabled}</p>
        </div>
      ) : (
        <>
          {notice && (
            <p className="payments-notice" role="status">
              {notice}
            </p>
          )}
          {errorMsg && (
            <p className="payments-error" role="alert">
              {errorMsg}
            </p>
          )}

          {/* Merchant Gateway Configurations */}
          <div className="payments-panel">
            <h3>{copy.gatewaysHeading}</h3>
            <div>
              <p className="profile-hint">{copy.providerCatalogHeading}</p>
              <ul className="payments-list">
                {providers.map((entry) => (
                  <li key={entry.provider} className="payments-card">
                    <div className="payments-card-header">
                      <strong>{copy.providers[entry.provider]}</strong>
                      <span
                        className="payments-badge"
                        data-verification={entry.verification_status}
                      >
                        {copy.verification[entry.verification_status]}
                      </span>
                    </div>
                    {entry.verification_status ===
                      "unverified_pending_official_docs" && (
                      <p className="payments-unverified-note">
                        {copy.unverifiedNotice}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            </div>

            {gateways.length === 0 ? (
              <p className="payments-empty">{copy.gatewaysEmpty}</p>
            ) : (
              <ul className="payments-list">
                {gateways.map((config) => (
                  <li key={config.id} className="payments-card">
                    <div className="payments-card-header">
                      <strong>
                        <bdi>{config.label}</bdi> —{" "}
                        {copy.providers[config.provider]}
                      </strong>
                      <div className="payments-actions">
                        <span className="payments-badge">
                          {config.is_active ? copy.active : copy.inactive}
                        </span>
                        {config.is_default && (
                          <span className="payments-badge">
                            {copy.defaultBadge}
                          </span>
                        )}
                      </div>
                    </div>
                    <dl className="payments-meta-grid">
                      <div>
                        <dt>{copy.merchantRef}</dt>
                        <dd>
                          <bdi>{config.merchant_ref}</bdi>
                        </dd>
                      </div>
                      <div>
                        <dt>{copy.secretPrefix}</dt>
                        <dd>
                          <code dir="ltr">{config.webhook_secret_prefix}</code>
                        </dd>
                      </div>
                      <div>
                        <dt>{copy.credentialsStored}</dt>
                        <dd>{config.has_credentials ? "✓" : "—"}</dd>
                      </div>
                    </dl>
                    {canConfigureGateways && (
                      <div className="payments-actions">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() =>
                            void handleToggleGateway(config, {
                              is_active: !config.is_active,
                            })
                          }
                        >
                          {config.is_active ? copy.deactivate : copy.activate}
                        </button>
                        {!config.is_default && config.is_active && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() =>
                              void handleToggleGateway(config, {
                                is_default: true,
                              })
                            }
                          >
                            {copy.makeDefault}
                          </button>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}

            {canConfigureGateways ? (
              <form onSubmit={handleGatewayCreate} noValidate>
                <div className="payments-form-grid">
                  <label>
                    {copy.provider}
                    <select
                      value={gwProvider}
                      disabled={busy}
                      onChange={(event) =>
                        setGwProvider(event.target.value as PaymentProvider)
                      }
                    >
                      {PAYMENT_PROVIDERS.map((p) => (
                        <option key={p} value={p}>
                          {copy.providers[p]}
                          {p !== "sandbox"
                            ? ` (${copy.verification.unverified_pending_official_docs})`
                            : ""}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    {copy.configLabel}
                    <input
                      value={gwLabel}
                      maxLength={80}
                      disabled={busy}
                      onChange={(event) => setGwLabel(event.target.value)}
                    />
                  </label>
                  <label>
                    {copy.merchantRef}
                    <input
                      dir="ltr"
                      value={gwMerchantRef}
                      maxLength={128}
                      disabled={busy}
                      onChange={(event) => setGwMerchantRef(event.target.value)}
                    />
                  </label>
                  <label>
                    {copy.apiKey}
                    <input
                      type="password"
                      dir="ltr"
                      autoComplete="off"
                      value={gwApiKey}
                      disabled={busy}
                      onChange={(event) => setGwApiKey(event.target.value)}
                    />
                  </label>
                  <label>
                    {copy.webhookSecret}
                    <input
                      type="password"
                      dir="ltr"
                      autoComplete="off"
                      value={gwWebhookSecret}
                      disabled={busy}
                      onChange={(event) =>
                        setGwWebhookSecret(event.target.value)
                      }
                    />
                  </label>
                </div>
                {gwProvider !== "sandbox" && (
                  <p className="payments-unverified-note">
                    {copy.unverifiedNotice}
                  </p>
                )}
                <label className="payments-checkbox">
                  <input
                    type="checkbox"
                    checked={gwIsDefault}
                    disabled={busy}
                    onChange={(event) => setGwIsDefault(event.target.checked)}
                  />
                  {copy.setDefault}
                </label>
                <div className="payments-actions">
                  <button
                    type="submit"
                    className="payments-primary-btn"
                    disabled={busy || !!deadline}
                  >
                    {busy ? copy.saving : copy.saveGateway}
                  </button>
                </div>
              </form>
            ) : (
              <p className="profile-hint">{copy.ownerOnlyGateways}</p>
            )}
          </div>

          {/* Checkout Initiation */}
          {canWrite && (
            <form
              className="payments-panel"
              onSubmit={handleInitiateCheckout}
              noValidate
            >
              <h3>{copy.checkoutHeading}</h3>
              <div className="payments-form-grid">
                <label>
                  {copy.billingRecordId}
                  <input
                    dir="ltr"
                    value={checkoutBillingId}
                    disabled={busy}
                    onChange={(event) =>
                      setCheckoutBillingId(event.target.value)
                    }
                  />
                </label>
                <label>
                  {copy.gatewayConfig}
                  <select
                    value={checkoutGatewayId}
                    disabled={busy}
                    onChange={(event) =>
                      setCheckoutGatewayId(event.target.value)
                    }
                  >
                    <option value="">{copy.useDefaultGateway}</option>
                    {gateways
                      .filter((g) => g.is_active)
                      .map((g) => (
                        <option key={g.id} value={g.id}>
                          {g.label} ({copy.providers[g.provider]})
                        </option>
                      ))}
                  </select>
                </label>
                <label>
                  {copy.checkoutAmount}
                  <input
                    inputMode="decimal"
                    dir="ltr"
                    placeholder="0.00"
                    value={checkoutAmount}
                    disabled={busy}
                    onChange={(event) => setCheckoutAmount(event.target.value)}
                  />
                </label>
              </div>
              <div className="payments-actions">
                <button
                  type="submit"
                  className="payments-primary-btn"
                  disabled={busy || !!deadline || !checkoutBillingId.trim()}
                >
                  {copy.startCheckoutBtn}
                </button>
              </div>
              {lastCheckout?.checkout_url && (
                <p className="payments-notice">
                  {copy.checkoutUrlLabel}:{" "}
                  <a
                    href={lastCheckout.checkout_url}
                    target="_blank"
                    rel="noreferrer"
                    dir="ltr"
                  >
                    {lastCheckout.checkout_url}
                  </a>
                </p>
              )}
            </form>
          )}

          {/* Payment Attempts */}
          <div className="payments-panel">
            <h3>{copy.attemptsHeading}</h3>
            <div className="payments-filters">
              <label>
                {copy.filterStatus}
                <select
                  value={filterStatus}
                  onChange={(event) => {
                    setAttemptsCursor(null);
                    setFilterStatus(
                      event.target.value as "" | PaymentAttemptStatus,
                    );
                  }}
                >
                  <option value="">{copy.allStatuses}</option>
                  {PAYMENT_ATTEMPT_STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {copy.statuses[status]}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {copy.filterReconciliation}
                <select
                  value={filterRecon}
                  onChange={(event) => {
                    setAttemptsCursor(null);
                    setFilterRecon(
                      event.target.value as "" | ReconciliationStatus,
                    );
                  }}
                >
                  <option value="">{copy.allReconciliation}</option>
                  {RECONCILIATION_STATUSES.map((status) => (
                    <option key={status} value={status}>
                      {copy.reconciliationStatuses[status]}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {loading ? (
              <p role="status">{copy.loading}</p>
            ) : attempts.length === 0 ? (
              <p className="payments-empty">{copy.attemptsEmpty}</p>
            ) : (
              <ul className="payments-list">
                {attempts.map((attempt) => (
                  <li key={attempt.id} className="payments-card">
                    <div className="payments-card-header">
                      <strong>
                        <code dir="ltr">{attempt.internal_reference}</code>
                      </strong>
                      <div className="payments-actions">
                        <span
                          className="payments-badge"
                          data-status={attempt.status}
                        >
                          {copy.statuses[attempt.status]}
                        </span>
                        {attempt.reconciliation_status !== "none" && (
                          <span
                            className="payments-badge"
                            data-reconciliation={attempt.reconciliation_status}
                          >
                            {
                              copy.reconciliationStatuses[
                                attempt.reconciliation_status
                              ]
                            }
                          </span>
                        )}
                      </div>
                    </div>

                    {attempt.reconciliation_status ===
                      "late_payment_review_required" && (
                      <div className="payments-review-banner" role="alert">
                        <p>{copy.latePaymentBanner}</p>
                        {canWrite && (
                          <div className="payments-actions">
                            <label>
                              {copy.resolutionCode}
                              <select
                                value={resolutionCodes[attempt.id] ?? "other"}
                                onChange={(event) =>
                                  setResolutionCodes((prev) => ({
                                    ...prev,
                                    [attempt.id]: event.target
                                      .value as ResolutionCode,
                                  }))
                                }
                              >
                                {RESOLUTION_CODES.map((code) => (
                                  <option key={code} value={code}>
                                    {copy.resolutionCodes[code]}
                                  </option>
                                ))}
                              </select>
                            </label>
                            <button
                              type="button"
                              disabled={busy}
                              onClick={() =>
                                void handleResolveReconciliation(attempt)
                              }
                            >
                              {copy.resolveBtn}
                            </button>
                          </div>
                        )}
                      </div>
                    )}

                    <dl className="payments-meta-grid">
                      <div>
                        <dt>{copy.amount}</dt>
                        <dd className="payments-tabular">
                          <bdi>
                            {formatMinorAmount(
                              attempt.amount_minor,
                              attempt.currency,
                              locale,
                            )}
                          </bdi>
                        </dd>
                      </div>
                      <div>
                        <dt>{copy.provider}</dt>
                        <dd>{copy.providers[attempt.provider]}</dd>
                      </div>
                      <div>
                        <dt>{copy.merchant}</dt>
                        <dd>
                          <bdi>{attempt.merchant_ref}</bdi>
                        </dd>
                      </div>
                      <div>
                        <dt>{copy.billingRef}</dt>
                        <dd>
                          <code dir="ltr">{attempt.billing_record_id}</code>
                        </dd>
                      </div>
                      {attempt.provider_tx_ref && (
                        <div>
                          <dt>{copy.providerRef}</dt>
                          <dd>
                            <code dir="ltr">{attempt.provider_tx_ref}</code>
                          </dd>
                        </div>
                      )}
                      {attempt.failure_code && (
                        <div>
                          <dt>{copy.failureCode}</dt>
                          <dd>
                            <code dir="ltr">{attempt.failure_code}</code>
                          </dd>
                        </div>
                      )}
                    </dl>

                    <div className="payments-actions">
                      {canWrite &&
                        (attempt.status === "unknown" ||
                          attempt.status === "pending") && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void handleReconcile(attempt)}
                          >
                            {copy.reconcileBtn}
                          </button>
                        )}
                      {canRefund && attempt.status === "succeeded" && (
                        <button
                          type="button"
                          className="payments-danger-btn"
                          disabled={busy}
                          onClick={() => void openRefundDialog(attempt)}
                        >
                          {copy.refundBtn}
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}

            <div className="payments-pagination">
              <button
                type="button"
                disabled={!attemptsPrev || busy}
                onClick={() => setAttemptsCursor(attemptsPrev)}
              >
                {copy.previous}
              </button>
              <button
                type="button"
                disabled={!attemptsNext || busy}
                onClick={() => setAttemptsCursor(attemptsNext)}
              >
                {copy.next}
              </button>
            </div>
          </div>

          {/* Refunds List */}
          <div className="payments-panel">
            <h3>{copy.refundsHeading}</h3>
            {refunds.length === 0 ? (
              <p className="payments-empty">{copy.refundsEmpty}</p>
            ) : (
              <ul className="payments-list">
                {refunds.map((refund) => (
                  <li key={refund.id} className="payments-card">
                    <div className="payments-card-header">
                      <strong>
                        <code dir="ltr">{refund.internal_reference}</code>
                      </strong>
                      <span
                        className="payments-badge"
                        data-status={refund.status}
                      >
                        {copy.refundStatuses[refund.status]}
                      </span>
                    </div>
                    <dl className="payments-meta-grid">
                      <div>
                        <dt>{copy.amount}</dt>
                        <dd className="payments-tabular">
                          <bdi>
                            {formatMinorAmount(
                              refund.amount_minor,
                              refund.currency,
                              locale,
                            )}
                          </bdi>
                        </dd>
                      </div>
                      <div>
                        <dt>{copy.refundReason}</dt>
                        <dd>{copy.reasonCodes[refund.reason_code]}</dd>
                      </div>
                      <div>
                        <dt>{copy.provider}</dt>
                        <dd>{copy.providers[refund.provider]}</dd>
                      </div>
                      <div>
                        <dt>{copy.merchant}</dt>
                        <dd>
                          <bdi>{refund.merchant_ref}</bdi>
                        </dd>
                      </div>
                    </dl>
                    {canRefund &&
                      (refund.status === "pending" ||
                        refund.status === "unknown") &&
                      providers.some(
                        (provider) =>
                          provider.provider === refund.provider &&
                          provider.enabled &&
                          provider.supported_capabilities.includes(
                            "verify_refund",
                          ),
                      ) && (
                        <button
                          type="button"
                          disabled={busy || Boolean(deadline)}
                          onClick={() =>
                            void handleRefundReconciliation(refund)
                          }
                        >
                          {copy.reconcileBtn}
                        </button>
                      )}
                  </li>
                ))}
              </ul>
            )}
            <div className="payments-pagination">
              <button
                type="button"
                disabled={!refundsPrev || busy}
                onClick={() => setRefundsCursor(refundsPrev)}
              >
                {copy.previous}
              </button>
              <button
                type="button"
                disabled={!refundsNext || busy}
                onClick={() => setRefundsCursor(refundsNext)}
              >
                {copy.next}
              </button>
            </div>
          </div>
        </>
      )}

      <dialog
        ref={refundDialogRef}
        onCancel={() => setRefundTarget(null)}
        aria-labelledby="payments-refund-dialog-title"
      >
        <h3 id="payments-refund-dialog-title">{copy.refundDialogTitle}</h3>
        <p>{copy.refundDialogBody}</p>
        {refundTarget && (
          <>
            <p className="payments-tabular">
              {copy.remainingRefundable}:{" "}
              <strong>
                <bdi>
                  {formatMinorAmount(
                    refundRemainingMinor,
                    refundTarget.currency,
                    locale,
                  )}
                </bdi>
              </strong>
            </p>
            <label>
              {copy.refundAmount}
              <input
                inputMode="decimal"
                dir="ltr"
                placeholder="0.00"
                value={refundAmountInput}
                onChange={(event) => setRefundAmountInput(event.target.value)}
              />
            </label>
            <label>
              {copy.refundReason}
              <select
                value={refundReason}
                onChange={(event) =>
                  setRefundReason(event.target.value as RefundReasonCode)
                }
              >
                {REFUND_REASON_CODES.map((reason) => (
                  <option key={reason} value={reason}>
                    {copy.reasonCodes[reason]}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
        <div className="payments-dialog-actions">
          <button type="button" onClick={() => setRefundTarget(null)}>
            {copy.cancel}
          </button>
          <button
            type="button"
            className="payments-danger-btn"
            disabled={busy || refundRemainingMinor <= 0}
            onClick={() => void confirmRefund()}
          >
            {copy.confirmRefund}
          </button>
        </div>
      </dialog>
    </section>
  );
}
