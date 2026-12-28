import { useEffect, useRef, useState, type FormEvent } from "react";
import { freeBusyMessages, type Locale } from "../i18n/messages";
import {
  listProviders,
  type LocalizedText,
  type ProviderRecord,
} from "./catalogApi";
import { listResources, type BookableResourceRecord } from "./resourceApi";
import {
  acceptFreeBusyGrant,
  createFreeBusyGrant,
  FreeBusyApiError,
  listFreeBusyGrants,
  queryCrossWorkspaceFreeBusy,
  revokeFreeBusyGrant,
  type CrossWorkspaceFreeBusyResult,
  type FreeBusyGrantDirection,
  type FreeBusyGrantPage,
  type FreeBusyGrantRecord,
  type FreeBusyGrantStatus,
  type FreeBusySubjectType,
} from "./freeBusyApi";

function isoToday(offsetDays = 0): string {
  const date = new Date();
  date.setUTCDate(date.getUTCDate() + offsetDays);
  return date.toISOString().slice(0, 10);
}

function daysBetweenInclusive(start: string, end: string): number {
  const s = Date.parse(`${start}T00:00:00Z`);
  const e = Date.parse(`${end}T00:00:00Z`);
  if (Number.isNaN(s) || Number.isNaN(e) || e < s) return -1;
  return Math.round((e - s) / 86400000) + 1;
}

function futureTimestamp(seconds: number): number {
  return Date.now() + seconds * 1000;
}

function localizedLabel(value: LocalizedText, locale: Locale): string {
  const primary = value[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? value.en : value.ar)?.trim();
  return fallback || "";
}

function statusLabel(
  status: FreeBusyGrantStatus,
  copy: (typeof freeBusyMessages)["en"] | (typeof freeBusyMessages)["ar"],
): string {
  if (status === "pending") return copy.statusPending;
  if (status === "active") return copy.statusActive;
  return copy.statusRevoked;
}

export function WorkspaceFreeBusySharing({
  locale,
  workspace,
  canManage,
}: {
  locale: Locale;
  workspace: string;
  canManage: boolean;
}) {
  const copy = freeBusyMessages[locale];

  const [grantPage, setGrantPage] = useState<FreeBusyGrantPage | null>(null);
  const [activeIncoming, setActiveIncoming] = useState<FreeBusyGrantRecord[]>(
    [],
  );
  const [cursor, setCursor] = useState<string | null>(null);
  const [directionFilter, setDirectionFilter] = useState<
    FreeBusyGrantDirection | ""
  >("");
  const [statusFilter, setStatusFilter] = useState<FreeBusyGrantStatus | "">(
    "",
  );
  const [revision, setRevision] = useState(0);

  const [providers, setProviders] = useState<ProviderRecord[]>([]);
  const [resources, setResources] = useState<BookableResourceRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);

  const [targetWorkspaceId, setTargetWorkspaceId] = useState("");
  const [subjectType, setSubjectType] =
    useState<FreeBusySubjectType>("provider");
  const [subjectId, setSubjectId] = useState("");
  const [manualSubjectId, setManualSubjectId] = useState("");
  const [expiresAtInput, setExpiresAtInput] = useState("");

  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<
    "createdNotice" | "acceptedNotice" | "revokedNotice" | null
  >(null);
  const [staleConflict, setStaleConflict] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [revokeTarget, setRevokeTarget] = useState<FreeBusyGrantRecord | null>(
    null,
  );
  const revokeDialogRef = useRef<HTMLDialogElement>(null);

  const [queryGrantId, setQueryGrantId] = useState("");
  const [startDate, setStartDate] = useState(() => isoToday(0));
  const [endDate, setEndDate] = useState(() => isoToday(6));
  const [queryBusy, setQueryBusy] = useState(false);
  const [queryError, setQueryError] = useState<string | null>(null);
  const [queryResult, setQueryResult] =
    useState<CrossWorkspaceFreeBusyResult | null>(null);

  const etagMap = useRef<Map<string, string>>(new Map());
  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);

  useEffect(() => {
    const controller = new AbortController();
    void Promise.all([
      listFreeBusyGrants(
        locale,
        workspace,
        {
          cursor,
          direction: directionFilter,
          status: statusFilter,
        },
        controller.signal,
      ),
      listFreeBusyGrants(
        locale,
        workspace,
        {
          limit: 100,
          direction: "incoming",
          status: "active",
        },
        controller.signal,
      ).catch(() => ({
        results: [] as FreeBusyGrantRecord[],
        next: null,
        previous: null,
      })),
    ])
      .then(([pageRes, incomingRes]) => {
        if (controller.signal.aborted) return;
        setGrantPage(pageRes);
        setActiveIncoming(incomingRes.results);
        const nextEtags = new Map<string, string>();
        for (const item of pageRes.results) {
          nextEtags.set(item.id, `"v${item.version}"`);
        }
        etagMap.current = nextEtags;
        setEntitlementDisabled(false);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (error instanceof FreeBusyApiError) {
          if (error.code === "authentication_required") {
            window.dispatchEvent(new Event("workspace-authority-lost"));
            return;
          }
          if (error.code === "entitlement_required") {
            setEntitlementDisabled(true);
            setGrantPage({ results: [], next: null, previous: null });
            setActiveIncoming([]);
            setLoading(false);
            return;
          }
        }
        // Defensively degrade optional cross-workspace panel on transport/404 errors
        // so unrelated WorkspacePage flows are never blocked.
        setGrantPage({ results: [], next: null, previous: null });
        setActiveIncoming([]);
        setLoading(false);
      });
    return () => controller.abort();
  }, [locale, workspace, cursor, directionFilter, statusFilter, revision]);

  useEffect(() => {
    if (!canManage) return;
    const controller = new AbortController();
    void Promise.all([
      listProviders(locale, workspace, { isActive: true }, controller.signal)
        .then((page) => page.results.filter((row) => row.is_active))
        .catch(() => [] as ProviderRecord[]),
      listResources(locale, workspace, {
        status: "active",
        limit: 100,
        signal: controller.signal,
      })
        .then((page) => page.results.filter((row) => row.status === "active"))
        .catch(() => [] as BookableResourceRecord[]),
    ]).then(([provRows, resRows]) => {
      if (controller.signal.aborted) return;
      setProviders(provRows);
      setResources(resRows);
    });
    return () => controller.abort();
  }, [locale, workspace, canManage]);

  useEffect(() => {
    const dialog = revokeDialogRef.current;
    if (!dialog) return;
    if (revokeTarget && !dialog.open) {
      dialog.showModal();
    } else if (!revokeTarget && dialog.open) {
      dialog.close();
    }
  }, [revokeTarget]);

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

  function handleMutationError(error: unknown) {
    if (error instanceof FreeBusyApiError) {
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
      if (error.code === "entitlement_required") {
        setEntitlementDisabled(true);
        return;
      }
      if (error.code === "validation_error") {
        setErrorMsg(copy.validationError);
        return;
      }
      if (error.code === "conflict") {
        setErrorMsg(copy.conflictError);
        return;
      }
      if (error.code === "invalid_state_transition") {
        setErrorMsg(copy.invalidStateError);
        return;
      }
      if (error.code === "not_found") {
        setErrorMsg(copy.grantUnavailable);
        setRevision((value) => value + 1);
        return;
      }
      if (error.code === "rate_limited") {
        setErrorMsg(copy.limitedError);
        if (error.retryAfter > 0) {
          setDeadline(futureTimestamp(error.retryAfter));
        }
        return;
      }
    }
    setErrorMsg(copy.unavailableError);
  }

  async function handleCreateGrant(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;
    setNotice(null);
    setStaleConflict(false);
    setErrorMsg(null);

    const resolvedSubjectId = (manualSubjectId.trim() || subjectId).trim();
    const trimmedTarget = targetWorkspaceId.trim();
    if (!trimmedTarget || !resolvedSubjectId) {
      setErrorMsg(copy.validationError);
      return;
    }

    let expiresAt: string | null = null;
    if (expiresAtInput.trim()) {
      const parsed = new Date(expiresAtInput);
      if (Number.isNaN(parsed.getTime())) {
        setErrorMsg(copy.validationError);
        return;
      }
      expiresAt = parsed.toISOString();
    }

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);

    try {
      const snapshot = await createFreeBusyGrant(
        locale,
        workspace,
        {
          target_workspace_id: trimmedTarget,
          subject_type: subjectType,
          subject_id: resolvedSubjectId,
          expires_at: expiresAt,
          key: crypto.randomUUID(),
        },
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      etagMap.current.set(snapshot.grant.id, snapshot.etag);
      setTargetWorkspaceId("");
      setSubjectId("");
      setManualSubjectId("");
      setExpiresAtInput("");
      setNotice("createdNotice");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      handleMutationError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  async function handleAcceptGrant(grant: FreeBusyGrantRecord) {
    if (busy || deadline) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setNotice(null);
    setStaleConflict(false);
    setErrorMsg(null);

    try {
      const etag = etagMap.current.get(grant.id) ?? `"v${grant.version}"`;
      const snapshot = await acceptFreeBusyGrant(
        locale,
        workspace,
        grant.id,
        etag,
        controller.signal,
        crypto.randomUUID(),
      );
      if (started !== generation.current || controller.signal.aborted) return;
      etagMap.current.set(snapshot.grant.id, snapshot.etag);
      setNotice("acceptedNotice");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      handleMutationError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  async function handleConfirmRevoke() {
    if (!revokeTarget || busy || deadline) return;
    const target = revokeTarget;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setNotice(null);
    setStaleConflict(false);
    setErrorMsg(null);

    try {
      const etag = etagMap.current.get(target.id) ?? `"v${target.version}"`;
      const snapshot = await revokeFreeBusyGrant(
        locale,
        workspace,
        target.id,
        etag,
        controller.signal,
        crypto.randomUUID(),
      );
      if (started !== generation.current || controller.signal.aborted) return;
      etagMap.current.set(snapshot.grant.id, snapshot.etag);
      setRevokeTarget(null);
      if (queryGrantId === target.id) {
        setQueryGrantId("");
        setQueryResult(null);
      }
      setNotice("revokedNotice");
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      setRevokeTarget(null);
      handleMutationError(error);
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  async function handleQueryFreeBusy(event: FormEvent) {
    event.preventDefault();
    if (queryBusy || deadline) return;
    setQueryError(null);
    setQueryResult(null);

    const span = daysBetweenInclusive(startDate, endDate);
    if (!queryGrantId || span < 1 || span > 7) {
      setQueryError(copy.rangeError);
      return;
    }

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setQueryBusy(true);

    try {
      const result = await queryCrossWorkspaceFreeBusy(
        locale,
        workspace,
        {
          grantId: queryGrantId,
          startDate,
          endDate,
        },
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      setQueryResult(result);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof FreeBusyApiError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (error.code === "not_found") {
          setQueryError(copy.grantUnavailable);
          setRevision((value) => value + 1);
          return;
        }
        if (error.code === "validation_error") {
          setQueryError(copy.rangeError);
          return;
        }
        if (error.code === "entitlement_required") {
          setEntitlementDisabled(true);
          return;
        }
        if (error.code === "rate_limited") {
          setQueryError(copy.limitedError);
          if (error.retryAfter > 0) {
            setDeadline(futureTimestamp(error.retryAfter));
          }
          return;
        }
      }
      setQueryError(copy.unavailableError);
    } finally {
      if (started === generation.current) setQueryBusy(false);
    }
  }

  const subjectOptions =
    subjectType === "provider"
      ? providers.map((p) => ({
          id: p.id,
          label: localizedLabel(p.display_name, locale) || p.id,
        }))
      : resources.map((r) => ({
          id: r.id,
          label: localizedLabel(r.name, locale) || r.code || r.id,
        }));

  return (
    <section
      className="workspace-free-busy"
      aria-labelledby="free-busy-heading"
      style={{ maxInlineSize: "100%", minInlineSize: 0 }}
    >
      <h2 id="free-busy-heading">{copy.heading}</h2>
      <p className="profile-hint">{copy.privacyNote}</p>

      {loading && <p role="status">{copy.loading}</p>}

      {!loading && entitlementDisabled && (
        <div className="profile-banner" role="status">
          <p>{copy.entitlementDisabled}</p>
        </div>
      )}

      {!loading && !entitlementDisabled && grantPage && (
        <>
          {staleConflict && (
            <div className="profile-banner" role="alert">
              <p>{copy.staleConflict}</p>
              <div className="registration-actions">
                <button
                  type="button"
                  onClick={() => {
                    setStaleConflict(false);
                    setRevision((value) => value + 1);
                  }}
                >
                  {copy.reload}
                </button>
              </div>
            </div>
          )}

          {notice && <p role="status">{copy[notice]}</p>}
          {errorMsg && <p role="alert">{errorMsg}</p>}

          <div
            className="registration-actions"
            style={{ flexWrap: "wrap", maxInlineSize: "100%" }}
          >
            <div>
              <label htmlFor="fb-direction-filter">
                {copy.directionFilter}
              </label>
              <select
                id="fb-direction-filter"
                value={directionFilter}
                onChange={(event) => {
                  setDirectionFilter(
                    event.target.value as FreeBusyGrantDirection | "",
                  );
                  setCursor(null);
                }}
              >
                <option value="">{copy.allDirections}</option>
                <option value="outgoing">{copy.outgoing}</option>
                <option value="incoming">{copy.incoming}</option>
              </select>
            </div>
            <div>
              <label htmlFor="fb-status-filter">{copy.statusFilter}</label>
              <select
                id="fb-status-filter"
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(
                    event.target.value as FreeBusyGrantStatus | "",
                  );
                  setCursor(null);
                }}
              >
                <option value="">{copy.allStatuses}</option>
                <option value="pending">{copy.statusPending}</option>
                <option value="active">{copy.statusActive}</option>
                <option value="revoked">{copy.statusRevoked}</option>
              </select>
            </div>
          </div>

          {grantPage.results.length === 0 ? (
            <p>{copy.emptyGrants}</p>
          ) : (
            <ul className="location-list" aria-label={copy.heading}>
              {grantPage.results.map((grant) => {
                const partnerId =
                  grant.direction === "outgoing"
                    ? grant.target_workspace_id
                    : grant.source_workspace_id;
                return (
                  <li key={grant.id} className="location-card">
                    <div className="location-card-header">
                      <div className="location-badges">
                        <span className="location-badge">
                          {grant.direction === "outgoing"
                            ? copy.outgoing
                            : copy.incoming}
                        </span>
                        <span className="location-badge">
                          {statusLabel(grant.status, copy)}
                        </span>
                        <span className="location-badge">
                          {grant.subject_type === "provider"
                            ? copy.subjectProvider
                            : copy.subjectResource}
                        </span>
                      </div>
                    </div>
                    <p style={{ overflowWrap: "anywhere" }}>
                      {copy.partnerWorkspace}: <bdi dir="ltr">{partnerId}</bdi>
                    </p>
                    <p style={{ overflowWrap: "anywhere" }}>
                      {copy.subjectLabel}:{" "}
                      <bdi dir="ltr">{grant.subject_id}</bdi>
                    </p>
                    <p>
                      {copy.expiresLabel}:{" "}
                      <bdi dir="ltr">{grant.expires_at ?? copy.noExpiry}</bdi>
                    </p>
                    {canManage && grant.status !== "revoked" && (
                      <div className="registration-actions">
                        {grant.direction === "incoming" &&
                          grant.status === "pending" && (
                            <button
                              type="button"
                              disabled={busy || !!deadline}
                              onClick={() => void handleAcceptGrant(grant)}
                            >
                              {busy ? copy.accepting : copy.accept}
                            </button>
                          )}
                        <button
                          type="button"
                          disabled={busy || !!deadline}
                          onClick={() => setRevokeTarget(grant)}
                        >
                          {copy.revoke}
                        </button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          {(grantPage.previous || grantPage.next) && (
            <div className="registration-actions">
              {grantPage.previous && (
                <button
                  type="button"
                  onClick={() => setCursor(grantPage.previous)}
                >
                  {copy.previous}
                </button>
              )}
              {grantPage.next && (
                <button type="button" onClick={() => setCursor(grantPage.next)}>
                  {copy.next}
                </button>
              )}
            </div>
          )}

          {canManage && (
            <>
              <h3>{copy.createHeading}</h3>
              <form
                onSubmit={(event) => void handleCreateGrant(event)}
                noValidate
              >
                <div>
                  <label htmlFor="fb-target-workspace">
                    {copy.targetWorkspaceLabel}
                  </label>
                  <input
                    id="fb-target-workspace"
                    dir="ltr"
                    value={targetWorkspaceId}
                    placeholder={copy.targetWorkspacePlaceholder}
                    disabled={busy}
                    onChange={(event) => {
                      setTargetWorkspaceId(event.target.value);
                      setErrorMsg(null);
                      setNotice(null);
                    }}
                  />
                </div>

                <div>
                  <label htmlFor="fb-subject-type">
                    {copy.subjectTypeLabel}
                  </label>
                  <select
                    id="fb-subject-type"
                    value={subjectType}
                    disabled={busy}
                    onChange={(event) => {
                      setSubjectType(event.target.value as FreeBusySubjectType);
                      setSubjectId("");
                      setManualSubjectId("");
                    }}
                  >
                    <option value="provider">{copy.subjectProvider}</option>
                    <option value="resource">{copy.subjectResource}</option>
                  </select>
                </div>

                {subjectOptions.length > 0 && (
                  <div>
                    <label htmlFor="fb-subject-select">
                      {copy.selectSubjectLabel}
                    </label>
                    <select
                      id="fb-subject-select"
                      value={subjectId}
                      disabled={busy}
                      onChange={(event) => {
                        setSubjectId(event.target.value);
                        if (event.target.value) setManualSubjectId("");
                        setErrorMsg(null);
                      }}
                    >
                      <option value="">{copy.selectSubjectPlaceholder}</option>
                      {subjectOptions.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.label}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                <div>
                  <label htmlFor="fb-subject-manual">
                    {copy.manualSubjectLabel}
                  </label>
                  <input
                    id="fb-subject-manual"
                    dir="ltr"
                    value={manualSubjectId}
                    placeholder={copy.targetWorkspacePlaceholder}
                    disabled={busy}
                    onChange={(event) => {
                      setManualSubjectId(event.target.value);
                      setErrorMsg(null);
                    }}
                  />
                </div>

                <div>
                  <label htmlFor="fb-expires-at">{copy.expiresAtLabel}</label>
                  <input
                    id="fb-expires-at"
                    type="datetime-local"
                    dir="ltr"
                    value={expiresAtInput}
                    disabled={busy}
                    onChange={(event) => {
                      setExpiresAtInput(event.target.value);
                      setErrorMsg(null);
                    }}
                  />
                </div>

                <div className="registration-actions">
                  <button type="submit" disabled={busy || !!deadline}>
                    {busy ? copy.creatingGrant : copy.createGrant}
                  </button>
                </div>
              </form>
            </>
          )}

          <h3>{copy.queryHeading}</h3>
          {activeIncoming.length === 0 ? (
            <p>{copy.emptyIncomingActive}</p>
          ) : (
            <form
              onSubmit={(event) => void handleQueryFreeBusy(event)}
              noValidate
            >
              <div>
                <label htmlFor="fb-query-grant">{copy.grantLabel}</label>
                <select
                  id="fb-query-grant"
                  value={queryGrantId}
                  disabled={queryBusy}
                  style={{ inlineSize: "100%", maxInlineSize: "100%" }}
                  onChange={(event) => {
                    setQueryGrantId(event.target.value);
                    setQueryError(null);
                  }}
                >
                  <option value="">{copy.selectGrant}</option>
                  {activeIncoming.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.subject_type === "provider"
                        ? copy.subjectProvider
                        : copy.subjectResource}{" "}
                      — {item.subject_id.slice(0, 8)}…
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="fb-start-date">{copy.startDate}</label>
                <input
                  id="fb-start-date"
                  type="date"
                  dir="ltr"
                  value={startDate}
                  disabled={queryBusy}
                  onChange={(event) => setStartDate(event.target.value)}
                />
              </div>
              <div>
                <label htmlFor="fb-end-date">{copy.endDate}</label>
                <input
                  id="fb-end-date"
                  type="date"
                  dir="ltr"
                  value={endDate}
                  disabled={queryBusy}
                  onChange={(event) => setEndDate(event.target.value)}
                />
              </div>
              <div className="registration-actions">
                <button type="submit" disabled={queryBusy || !!deadline}>
                  {queryBusy ? copy.querying : copy.queryButton}
                </button>
              </div>
            </form>
          )}

          {queryError && <p role="alert">{queryError}</p>}

          {queryResult && (
            <>
              <h4>{copy.opaqueHeading}</h4>
              {queryResult.opaque_busy_intervals.length === 0 ? (
                <p>{copy.noBusyIntervals}</p>
              ) : (
                <ul className="location-list" aria-label={copy.opaqueHeading}>
                  {queryResult.opaque_busy_intervals.map((block) => (
                    <li
                      key={`${block.occupied_start}-${block.occupied_end}`}
                      className="location-card"
                    >
                      <div className="location-card-header">
                        <span className="location-badge">
                          {copy.unavailableLabel}
                        </span>
                        <bdi
                          dir="ltr"
                          style={{
                            overflowWrap: "anywhere",
                            fontSize: "0.875rem",
                          }}
                        >
                          {block.occupied_start} – {block.occupied_end}
                        </bdi>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}

          <dialog
            ref={revokeDialogRef}
            aria-labelledby="fb-revoke-dialog-title"
            onCancel={(event) => {
              event.preventDefault();
              if (!busy) setRevokeTarget(null);
            }}
          >
            <h3 id="fb-revoke-dialog-title">{copy.revokeDialogTitle}</h3>
            <p>{copy.revokeDialogBody}</p>
            <div className="registration-actions">
              <button
                type="button"
                disabled={busy || !!deadline}
                onClick={() => void handleConfirmRevoke()}
              >
                {busy ? copy.revoking : copy.confirmRevoke}
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => setRevokeTarget(null)}
              >
                {copy.cancel}
              </button>
            </div>
          </dialog>
        </>
      )}
    </section>
  );
}
