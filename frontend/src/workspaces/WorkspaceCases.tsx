import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { legalCasesMessages, type Locale } from "../i18n/messages";
import { listCustomers, type CustomerRecord } from "./customerApi";
import {
  CASE_STATUSES,
  createCase,
  createCaseParty,
  deleteCaseParty,
  getCase,
  LegalApiError,
  listCaseParties,
  listCases,
  PARTY_ROLES,
  transitionCase,
  updateCase,
  updateCaseParty,
  type CaseCreatePayload,
  type CaseParty,
  type CaseStatus,
  type CaseTransitionAction,
  type LegalCase,
  type PartyRole,
} from "./legalApi";
import {
  listBranches,
  listDepartments,
  orgLocalizedLabel,
  type BranchRecord,
  type DepartmentRecord,
} from "./organizationApi";
import { listMemberships, type Membership } from "./staffApi";
import { WorkspaceCaseDocuments } from "./WorkspaceCaseDocuments";
import { WorkspaceCaseTasks } from "./WorkspaceCaseTasks";

const CASE_TYPES = [
  "litigation",
  "corporate",
  "advisory",
  "family",
  "real_estate",
  "employment",
  "other",
] as const;

type CaseTab = "parties" | "documents" | "tasks";

function allowedCaseActions(status: CaseStatus): CaseTransitionAction[] {
  if (status === "open") return ["start", "hold", "close", "archive"];
  if (status === "in_progress") return ["hold", "close", "archive"];
  if (status === "on_hold") return ["start", "close", "archive"];
  if (status === "closed") return ["reopen", "archive"];
  return [];
}

function formatDateTime(value: string | null, locale: Locale): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat(
    locale === "ar" ? "ar-EG-u-nu-latn" : "en-US",
    { dateStyle: "medium", timeStyle: "short" },
  ).format(parsed);
}

function mapCaseError(
  error: unknown,
  copy: (typeof legalCasesMessages)["en"] | (typeof legalCasesMessages)["ar"],
): string {
  if (error instanceof LegalApiError) {
    if (
      error.code === "precondition_failed" ||
      error.code === "precondition_required" ||
      error.code === "stale_version"
    )
      return copy.errors.stale;
    if (error.code === "invalid_state_transition")
      return copy.errors.invalidState;
    if (error.code === "validation_error") return copy.errors.validation;
    if (error.code === "idempotency_key_reused") return copy.errors.keyReused;
    if (error.code === "idempotency_in_progress") return copy.errors.inProgress;
    if (error.code === "rate_limited") return copy.errors.limited;
    if (error.code === "service_unavailable") return copy.errors.unavailable;
    if (error.code === "permission_denied") return copy.errors.denied;
  }
  return copy.errors.failed;
}

export function WorkspaceCases({
  locale,
  workspace,
  canWrite = true,
  isOwner = false,
}: {
  locale: Locale;
  workspace: string;
  canWrite?: boolean;
  isOwner?: boolean;
}) {
  const copy = legalCasesMessages[locale];
  const [cases, setCases] = useState<LegalCase[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<Array<string | null>>([]);
  const [currentCursor, setCurrentCursor] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<"" | CaseStatus>("");
  const [filterType, setFilterType] = useState("");
  const [revision, setRevision] = useState(0);

  const [branches, setBranches] = useState<BranchRecord[]>([]);
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);
  const [members, setMembers] = useState<Membership[]>([]);
  const [customers, setCustomers] = useState<CustomerRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Create / edit case form
  const [editing, setEditing] = useState<{
    item: LegalCase;
    etag: string;
  } | null>(null);
  const [title, setTitle] = useState("");
  const [caseType, setCaseType] = useState<string>("litigation");
  const [summary, setSummary] = useState("");
  const [branchId, setBranchId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [leadAccountId, setLeadAccountId] = useState("");
  const [pendingCreate, setPendingCreate] = useState<{
    payload: CaseCreatePayload;
    key: string;
  } | null>(null);

  // Selected case detail & tabs
  const [selected, setSelected] = useState<LegalCase | null>(null);
  const [selectedEtag, setSelectedEtag] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<CaseTab>("parties");
  const [parties, setParties] = useState<CaseParty[]>([]);
  const [partiesLoading, setPartiesLoading] = useState(false);

  // Party form
  const [editingParty, setEditingParty] = useState<CaseParty | null>(null);
  const [partyRole, setPartyRole] = useState<PartyRole>("client");
  const [partyName, setPartyName] = useState("");
  const [partyCustomerId, setPartyCustomerId] = useState("");
  const [partyEmail, setPartyEmail] = useState("");
  const [partyPhone, setPartyPhone] = useState("");

  // Dialogs
  const [confirmAction, setConfirmAction] = useState<{
    item: LegalCase;
    action: "close" | "archive";
  } | null>(null);
  const [removePartyTarget, setRemovePartyTarget] = useState<CaseParty | null>(
    null,
  );
  const confirmDialogRef = useRef<HTMLDialogElement>(null);
  const removePartyDialogRef = useRef<HTMLDialogElement>(null);
  const transitionKeyRef = useRef<{ fingerprint: string; key: string } | null>(
    null,
  );

  const generation = useRef(0);
  const alive = useRef(true);

  const resetCaseForm = useCallback(() => {
    setEditing(null);
    setPendingCreate(null);
    setTitle("");
    setCaseType("litigation");
    setSummary("");
    setBranchId("");
    setDepartmentId("");
    setLeadAccountId("");
  }, []);

  const resetPartyForm = useCallback(() => {
    setEditingParty(null);
    setPartyRole("client");
    setPartyName("");
    setPartyCustomerId("");
    setPartyEmail("");
    setPartyPhone("");
  }, []);

  const concealAll = useCallback(() => {
    generation.current += 1;
    setCases([]);
    setNextCursor(null);
    setCursorHistory([]);
    setCurrentCursor(null);
    setSelected(null);
    setSelectedEtag(null);
    setParties([]);
    setEditing(null);
    setPendingCreate(null);
    setConfirmAction(null);
    setRemovePartyTarget(null);
    transitionKeyRef.current = null;
  }, []);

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
    const dialog = confirmDialogRef.current;
    if (!dialog) return;
    if (confirmAction && !dialog.open) dialog.showModal();
    if (!confirmAction && dialog.open) dialog.close();
  }, [confirmAction]);

  useEffect(() => {
    const dialog = removePartyDialogRef.current;
    if (!dialog) return;
    if (removePartyTarget && !dialog.open) dialog.showModal();
    if (!removePartyTarget && dialog.open) dialog.close();
  }, [removePartyTarget]);

  const handleFatal = useCallback(
    (error: unknown, isRead = false): boolean => {
      if (error instanceof LegalApiError) {
        if (error.code === "entitlement_required") {
          concealAll();
          setEntitlementDisabled(true);
          return true;
        }
        if (
          error.status === 401 ||
          error.code === "authentication_required" ||
          error.status === 403 ||
          error.code === "permission_denied" ||
          (isRead && (error.status === 404 || error.code === "not_found"))
        ) {
          concealAll();
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return true;
        }
        if (error.retryAfter > 0) {
          setDeadline(Date.now() + error.retryAfter * 1000);
        }
      }
      return false;
    },
    [concealAll],
  );

  useEffect(() => {
    const controller = new AbortController();
    const requestGen = ++generation.current;
    void listCases(locale, workspace, {
      status: filterStatus || undefined,
      caseType: filterType || undefined,
      limit: 20,
      cursor: currentCursor,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setCases(page.items);
        setNextCursor(page.next_cursor);
        setEntitlementDisabled(false);
        setErrorMsg(null);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setLoading(false);
        if (!handleFatal(error, true)) {
          setErrorMsg(mapCaseError(error, copy));
        }
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    filterStatus,
    filterType,
    currentCursor,
    revision,
    handleFatal,
    copy,
  ]);

  useEffect(() => {
    if (!canWrite && !isOwner) return;
    const controller = new AbortController();
    void listBranches(locale, workspace, {
      status: "active",
      signal: controller.signal,
    })
      .then((page) => {
        if (!controller.signal.aborted) setBranches(page.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setBranches([]);
      });
    void listDepartments(locale, workspace, {
      status: "active",
      signal: controller.signal,
    })
      .then((page) => {
        if (!controller.signal.aborted) setDepartments(page.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setDepartments([]);
      });
    void listCustomers(locale, workspace, { isActive: true }, controller.signal)
      .then((page) => {
        if (!controller.signal.aborted) setCustomers(page.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setCustomers([]);
      });
    if (isOwner) {
      void listMemberships(locale, workspace, { signal: controller.signal })
        .then((page) => {
          if (!controller.signal.aborted) setMembers(page.results);
        })
        .catch(() => {
          if (!controller.signal.aborted) setMembers([]);
        });
    }
    return () => controller.abort();
  }, [locale, workspace, canWrite, isOwner]);

  const refreshList = useCallback(() => {
    setCursorHistory([]);
    setCurrentCursor(null);
    setRevision((v) => v + 1);
  }, []);

  const loadParties = useCallback(
    async (caseId: string) => {
      setPartiesLoading(true);
      try {
        const items = await listCaseParties(locale, workspace, caseId);
        if (!alive.current) return;
        setParties(items);
      } catch (error) {
        if (!alive.current) return;
        setParties([]);
        if (!handleFatal(error, true)) {
          setErrorMsg(mapCaseError(error, copy));
        }
      } finally {
        if (alive.current) setPartiesLoading(false);
      }
    },
    [locale, workspace, handleFatal, copy],
  );

  async function openCaseDetail(item: LegalCase) {
    setErrorMsg(null);
    setNotice(null);
    resetPartyForm();
    setSelected(item);
    setSelectedEtag(`"${item.version}"`);
    setActiveTab("parties");
    try {
      const fresh = await getCase(locale, workspace, item.id);
      if (!alive.current) return;
      setSelected(fresh.item);
      setSelectedEtag(fresh.etag);
      await loadParties(fresh.item.id);
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error, true)) {
        setErrorMsg(mapCaseError(error, copy));
      }
    }
  }

  async function startEditCase(item: LegalCase) {
    setErrorMsg(null);
    setNotice(null);
    setPendingCreate(null);
    try {
      const fresh = await getCase(locale, workspace, item.id);
      if (!alive.current) return;
      if (fresh.item.status === "archived") {
        setErrorMsg(copy.archivedLockedNotice);
        return;
      }
      setEditing(fresh);
      setTitle(fresh.item.title);
      setCaseType(fresh.item.case_type);
      setSummary(fresh.item.summary);
      setBranchId(fresh.item.branch_id ?? "");
      setDepartmentId(fresh.item.department_id ?? "");
      setLeadAccountId(fresh.item.lead_account_id ?? "");
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error, true)) {
        setErrorMsg(mapCaseError(error, copy));
      }
    }
  }

  async function executeCreate(payload: CaseCreatePayload, key: string) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setPendingCreate({ payload, key });
    try {
      const result = await createCase(locale, workspace, payload, key);
      if (!alive.current) return;
      resetCaseForm();
      setSelected(result.item);
      setSelectedEtag(result.etag);
      setActiveTab("parties");
      setParties([]);
      setNotice(
        result.replayed
          ? copy.replayedNotice
          : `${copy.createdNotice} ${result.item.case_number}`,
      );
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof LegalApiError &&
        (error.code === "rate_limited" ||
          error.code === "service_unavailable" ||
          error.code === "idempotency_in_progress" ||
          error.code === "transport_error")
      ) {
        if (error.retryAfter > 0) {
          setDeadline(Date.now() + error.retryAfter * 1000);
        }
        setErrorMsg(mapCaseError(error, copy));
        return;
      }
      setPendingCreate(null);
      if (!handleFatal(error)) {
        setErrorMsg(mapCaseError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleCaseSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;
    if (pendingCreate && !editing) {
      void executeCreate(pendingCreate.payload, pendingCreate.key);
      return;
    }
    const trimmedTitle = title.trim();
    const trimmedType = caseType.trim();
    if (!trimmedTitle || !trimmedType) {
      setErrorMsg(copy.invalidForm);
      return;
    }
    const payload: CaseCreatePayload = {
      title: trimmedTitle,
      case_type: trimmedType,
      summary: summary.trim(),
      branch_id: branchId || null,
      department_id: branchId && departmentId ? departmentId : null,
      lead_account_id: leadAccountId || null,
    };

    if (editing) {
      setBusy(true);
      setErrorMsg(null);
      setNotice(null);
      try {
        const result = await updateCase(
          locale,
          workspace,
          editing.item.id,
          payload,
          editing.etag,
        );
        if (!alive.current) return;
        resetCaseForm();
        if (selected?.id === result.item.id) {
          setSelected(result.item);
          setSelectedEtag(result.etag);
        }
        setNotice(copy.updatedNotice);
        refreshList();
      } catch (error) {
        if (!alive.current) return;
        if (
          error instanceof LegalApiError &&
          (error.code === "precondition_failed" ||
            error.code === "precondition_required" ||
            error.code === "stale_version")
        ) {
          setEditing(null);
          refreshList();
        }
        if (!handleFatal(error)) {
          setErrorMsg(mapCaseError(error, copy));
        }
      } finally {
        if (alive.current) setBusy(false);
      }
      return;
    }

    void executeCreate(payload, crypto.randomUUID());
  }

  async function executeTransition(
    item: LegalCase,
    action: CaseTransitionAction,
  ) {
    if (busy || deadline) return;
    setConfirmAction(null);
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const etag =
        selected?.id === item.id && selectedEtag
          ? selectedEtag
          : `"${item.version}"`;
      const fingerprint = JSON.stringify([item.id, action, etag]);
      const key =
        transitionKeyRef.current?.fingerprint === fingerprint
          ? transitionKeyRef.current.key
          : crypto.randomUUID();
      transitionKeyRef.current = { fingerprint, key };
      const result = await transitionCase(
        locale,
        workspace,
        item.id,
        action,
        etag,
        { idempotencyKey: key },
      );
      if (!alive.current) return;
      transitionKeyRef.current = null;
      if (editing?.item.id === item.id) resetCaseForm();
      if (selected?.id === item.id) {
        setSelected(result.item);
        setSelectedEtag(result.etag);
      }
      setNotice(result.replayed ? copy.replayedNotice : copy.transitionNotice);
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof LegalApiError &&
        (error.code === "precondition_failed" ||
          error.code === "precondition_required" ||
          error.code === "stale_version" ||
          error.code === "invalid_state_transition")
      ) {
        transitionKeyRef.current = null;
        refreshList();
        if (selected?.id === item.id) {
          void openCaseDetail(item);
        }
      }
      if (!handleFatal(error)) {
        setErrorMsg(mapCaseError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handlePartySubmit(event: FormEvent) {
    event.preventDefault();
    if (!selected || selected.status === "archived" || busy || deadline) return;
    const trimmedName = partyName.trim();
    if (!trimmedName) {
      setErrorMsg(copy.invalidPartyForm);
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const payload = {
        party_role: partyRole,
        display_name: trimmedName,
        customer_id: partyCustomerId || null,
        contact_email: partyEmail.trim(),
        contact_phone: partyPhone.trim(),
      };
      if (editingParty) {
        const updated = await updateCaseParty(
          locale,
          workspace,
          selected.id,
          editingParty.id,
          payload,
        );
        if (!alive.current) return;
        setParties((prev) =>
          prev.map((row) => (row.id === updated.id ? updated : row)),
        );
        resetPartyForm();
        setNotice(copy.partyUpdatedNotice);
      } else {
        const { party } = await createCaseParty(
          locale,
          workspace,
          selected.id,
          payload,
          { idempotencyKey: crypto.randomUUID() },
        );
        if (!alive.current) return;
        setParties((prev) => [...prev, party]);
        resetPartyForm();
        setNotice(copy.partyAddedNotice);
      }
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error)) {
        setErrorMsg(mapCaseError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleRemoveParty(party: CaseParty) {
    if (!selected || busy || deadline) return;
    setRemovePartyTarget(null);
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      await deleteCaseParty(locale, workspace, selected.id, party.id);
      if (!alive.current) return;
      setParties((prev) => prev.filter((row) => row.id !== party.id));
      if (editingParty?.id === party.id) resetPartyForm();
      setNotice(copy.partyRemovedNotice);
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error)) {
        setErrorMsg(mapCaseError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  const activeMembers = members.filter((m) => m.status === "active");
  const filteredDepartments = departments.filter(
    (dept) => !branchId || dept.branch_id === branchId,
  );
  const memberEmailByAccountId = new Map(
    members.map((m) => [m.user_id, m.user_email]),
  );
  const customerNameById = new Map(customers.map((c) => [c.id, c.full_name]));

  return (
    <section
      className="workspace-cases"
      aria-labelledby="workspace-cases-heading"
    >
      <div className="legal-header">
        <div>
          <h2 id="workspace-cases-heading">{copy.heading}</h2>
          <p className="profile-hint">{copy.subheading}</p>
        </div>
        <button type="button" onClick={refreshList} disabled={busy}>
          {copy.reload}
        </button>
      </div>

      {entitlementDisabled ? (
        <div className="legal-panel" role="status">
          <p>{copy.entitlementDisabled}</p>
        </div>
      ) : (
        <>
          {!canWrite && (
            <p className="profile-hint" role="status">
              {copy.readOnlyNotice}
            </p>
          )}
          {notice && (
            <p className="legal-notice" role="status">
              {notice}
            </p>
          )}
          {errorMsg && (
            <p className="legal-error" role="alert">
              {errorMsg}
            </p>
          )}

          {pendingCreate && !busy && (
            <div className="legal-actions">
              <button
                type="button"
                className="legal-primary-btn"
                disabled={!!deadline}
                onClick={() =>
                  void executeCreate(pendingCreate.payload, pendingCreate.key)
                }
              >
                {copy.retryBtn}
              </button>
              <button
                type="button"
                onClick={() => {
                  setPendingCreate(null);
                  setErrorMsg(null);
                }}
              >
                {copy.discardBtn}
              </button>
            </div>
          )}

          {canWrite && (
            <form
              className="legal-panel"
              onSubmit={handleCaseSubmit}
              noValidate
            >
              <h3>{editing ? copy.editHeading : copy.createHeading}</h3>
              <div className="legal-form-grid">
                <label>
                  {copy.titleLabel}
                  <input
                    maxLength={200}
                    value={title}
                    disabled={busy}
                    onChange={(event) => {
                      setPendingCreate(null);
                      setTitle(event.target.value);
                    }}
                  />
                </label>
                <label>
                  {copy.caseTypeLabel}
                  <select
                    value={caseType}
                    disabled={busy}
                    onChange={(event) => {
                      setPendingCreate(null);
                      setCaseType(event.target.value);
                    }}
                  >
                    {CASE_TYPES.map((ct) => (
                      <option key={ct} value={ct}>
                        {copy.caseTypes[ct]}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {copy.branchLabel}
                  <select
                    value={branchId}
                    disabled={busy}
                    onChange={(event) => {
                      setPendingCreate(null);
                      setBranchId(event.target.value);
                      setDepartmentId("");
                    }}
                  >
                    <option value="">{copy.allBranches}</option>
                    {branches.map((branch) => (
                      <option key={branch.id} value={branch.id}>
                        {orgLocalizedLabel(branch.name, locale)}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {copy.departmentLabel}
                  <select
                    value={departmentId}
                    disabled={busy || !branchId}
                    onChange={(event) => {
                      setPendingCreate(null);
                      setDepartmentId(event.target.value);
                    }}
                  >
                    <option value="">{copy.allDepartments}</option>
                    {filteredDepartments.map((dept) => (
                      <option key={dept.id} value={dept.id}>
                        {orgLocalizedLabel(dept.name, locale)}
                      </option>
                    ))}
                  </select>
                </label>
                {activeMembers.length > 0 && (
                  <label>
                    {copy.leadLabel}
                    <select
                      value={leadAccountId}
                      disabled={busy}
                      onChange={(event) => {
                        setPendingCreate(null);
                        setLeadAccountId(event.target.value);
                      }}
                    >
                      <option value="">{copy.unassigned}</option>
                      {activeMembers.map((member) => (
                        <option key={member.user_id} value={member.user_id}>
                          {member.user_email}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
              <label>
                {copy.summaryLabel}
                <textarea
                  value={summary}
                  disabled={busy}
                  onChange={(event) => {
                    setPendingCreate(null);
                    setSummary(event.target.value);
                  }}
                />
              </label>
              <div className="legal-actions">
                <button
                  type="submit"
                  className="legal-primary-btn"
                  disabled={busy || !!deadline}
                >
                  {editing ? copy.saveBtn : copy.createBtn}
                </button>
                {editing && (
                  <button type="button" disabled={busy} onClick={resetCaseForm}>
                    {copy.cancelEditBtn}
                  </button>
                )}
              </div>
            </form>
          )}

          <div className="legal-filters">
            <label>
              {copy.filterStatus}
              <select
                value={filterStatus}
                onChange={(event) => {
                  setFilterStatus(event.target.value as "" | CaseStatus);
                  setCursorHistory([]);
                  setCurrentCursor(null);
                }}
              >
                <option value="">{copy.filterAll}</option>
                {CASE_STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {copy.statuses[st]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {copy.filterType}
              <select
                value={filterType}
                onChange={(event) => {
                  setFilterType(event.target.value);
                  setCursorHistory([]);
                  setCurrentCursor(null);
                }}
              >
                <option value="">{copy.filterAll}</option>
                {CASE_TYPES.map((ct) => (
                  <option key={ct} value={ct}>
                    {copy.caseTypes[ct]}
                  </option>
                ))}
              </select>
            </label>
          </div>

          {loading ? (
            <p role="status">{copy.loading}</p>
          ) : cases.length === 0 ? (
            <p className="legal-empty">{copy.empty}</p>
          ) : (
            <ul className="legal-list">
              {cases.map((item) => {
                const actions = canWrite ? allowedCaseActions(item.status) : [];
                return (
                  <li key={item.id} className="legal-card">
                    <div className="legal-card-header">
                      <div>
                        <strong>
                          <bdi>{item.title}</bdi>
                        </strong>
                        <div className="profile-hint">
                          <span dir="ltr">{item.case_number}</span>
                        </div>
                      </div>
                      <div className="legal-actions">
                        <span
                          className="legal-badge"
                          data-type={item.case_type}
                        >
                          {copy.caseTypes[
                            item.case_type as keyof typeof copy.caseTypes
                          ] ?? item.case_type}
                        </span>
                        <span className="legal-badge" data-status={item.status}>
                          {copy.statuses[item.status]}
                        </span>
                      </div>
                    </div>
                    {item.summary && (
                      <p className="legal-description">
                        <bdi>{item.summary}</bdi>
                      </p>
                    )}
                    <div className="legal-actions">
                      <button
                        type="button"
                        className="legal-primary-btn"
                        disabled={busy}
                        onClick={() => void openCaseDetail(item)}
                      >
                        {copy.selectBtn}
                      </button>
                      {canWrite && item.status !== "archived" && (
                        <button
                          type="button"
                          disabled={busy || !!deadline}
                          onClick={() => void startEditCase(item)}
                        >
                          {copy.editBtn}
                        </button>
                      )}
                      {actions.map((action) => (
                        <button
                          key={action}
                          type="button"
                          className={
                            action === "archive"
                              ? "legal-danger-btn"
                              : undefined
                          }
                          disabled={busy || !!deadline}
                          onClick={() => {
                            if (action === "close" || action === "archive") {
                              setConfirmAction({ item, action });
                            } else {
                              void executeTransition(item, action);
                            }
                          }}
                        >
                          {copy.actions[action]}
                        </button>
                      ))}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          {(cursorHistory.length > 0 || nextCursor) && (
            <div className="legal-pagination">
              <button
                type="button"
                disabled={cursorHistory.length === 0 || busy}
                onClick={() => {
                  const prev = cursorHistory[cursorHistory.length - 1] ?? null;
                  setCursorHistory((hist) => hist.slice(0, -1));
                  setCurrentCursor(prev);
                }}
              >
                {copy.previousPage}
              </button>
              <button
                type="button"
                disabled={!nextCursor || busy}
                onClick={() => {
                  if (!nextCursor) return;
                  setCursorHistory((hist) => [...hist, currentCursor]);
                  setCurrentCursor(nextCursor);
                }}
              >
                {copy.nextPage}
              </button>
            </div>
          )}

          {selected && (
            <article className="legal-panel legal-case-detail">
              <div className="legal-card-header">
                <div>
                  <h3>
                    <bdi>{selected.title}</bdi>
                  </h3>
                  <p className="profile-hint">
                    {copy.caseNumberLabel}:{" "}
                    <span dir="ltr">{selected.case_number}</span>
                  </p>
                </div>
                <div className="legal-actions">
                  <span className="legal-badge" data-status={selected.status}>
                    {copy.statuses[selected.status]}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setSelected(null);
                      setSelectedEtag(null);
                      setParties([]);
                    }}
                  >
                    {copy.closeDetailBtn}
                  </button>
                </div>
              </div>

              {selected.status === "archived" && (
                <p className="legal-notice" role="status">
                  {copy.archivedLockedNotice}
                </p>
              )}

              <dl className="legal-meta-grid">
                <div>
                  <dt>{copy.caseTypeLabel}</dt>
                  <dd>
                    {copy.caseTypes[
                      selected.case_type as keyof typeof copy.caseTypes
                    ] ?? selected.case_type}
                  </dd>
                </div>
                <div>
                  <dt>{copy.openedAtLabel}</dt>
                  <dd>
                    <time dateTime={selected.opened_at} dir="ltr">
                      {formatDateTime(selected.opened_at, locale)}
                    </time>
                  </dd>
                </div>
                <div>
                  <dt>{copy.closedAtLabel}</dt>
                  <dd>
                    <time dateTime={selected.closed_at ?? undefined} dir="ltr">
                      {formatDateTime(selected.closed_at, locale)}
                    </time>
                  </dd>
                </div>
                <div>
                  <dt>{copy.leadLabel}</dt>
                  <dd dir="ltr">
                    {selected.lead_account_id
                      ? (memberEmailByAccountId.get(selected.lead_account_id) ??
                        selected.lead_account_id)
                      : copy.unassigned}
                  </dd>
                </div>
                <div>
                  <dt>{copy.versionLabel}</dt>
                  <dd dir="ltr">{selected.version}</dd>
                </div>
              </dl>

              <div className="legal-tabs" role="tablist">
                {(["parties", "documents", "tasks"] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    role="tab"
                    aria-selected={activeTab === tab}
                    className={
                      activeTab === tab ? "legal-tab-active" : undefined
                    }
                    onClick={() => setActiveTab(tab)}
                  >
                    {copy.tabs[tab]}
                  </button>
                ))}
              </div>

              {activeTab === "parties" && (
                <div role="tabpanel">
                  <h4>{copy.partiesHeading}</h4>
                  {canWrite && selected.status !== "archived" && (
                    <form
                      className="legal-panel"
                      onSubmit={handlePartySubmit}
                      noValidate
                    >
                      <h5>
                        {editingParty
                          ? copy.editPartyHeading
                          : copy.addPartyHeading}
                      </h5>
                      <div className="legal-form-grid">
                        <label>
                          {copy.partyRoleLabel}
                          <select
                            value={partyRole}
                            disabled={busy}
                            onChange={(event) =>
                              setPartyRole(event.target.value as PartyRole)
                            }
                          >
                            {PARTY_ROLES.map((role) => (
                              <option key={role} value={role}>
                                {copy.partyRoles[role]}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          {copy.partyNameLabel}
                          <input
                            maxLength={160}
                            value={partyName}
                            disabled={busy}
                            onChange={(event) =>
                              setPartyName(event.target.value)
                            }
                          />
                        </label>
                        <label>
                          {copy.partyCustomerLabel}
                          <select
                            value={partyCustomerId}
                            disabled={busy}
                            onChange={(event) =>
                              setPartyCustomerId(event.target.value)
                            }
                          >
                            <option value="">{copy.noCustomerLink}</option>
                            {customers.map((customer) => (
                              <option key={customer.id} value={customer.id}>
                                {customer.full_name}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          {copy.partyEmailLabel}
                          <input
                            type="email"
                            dir="ltr"
                            maxLength={254}
                            value={partyEmail}
                            disabled={busy}
                            onChange={(event) =>
                              setPartyEmail(event.target.value)
                            }
                          />
                        </label>
                        <label>
                          {copy.partyPhoneLabel}
                          <input
                            type="tel"
                            dir="ltr"
                            maxLength={32}
                            value={partyPhone}
                            disabled={busy}
                            onChange={(event) =>
                              setPartyPhone(event.target.value)
                            }
                          />
                        </label>
                      </div>
                      <div className="legal-actions">
                        <button
                          type="submit"
                          className="legal-primary-btn"
                          disabled={busy || !!deadline}
                        >
                          {editingParty ? copy.savePartyBtn : copy.addPartyBtn}
                        </button>
                        {editingParty && (
                          <button
                            type="button"
                            disabled={busy}
                            onClick={resetPartyForm}
                          >
                            {copy.cancelEditBtn}
                          </button>
                        )}
                      </div>
                    </form>
                  )}

                  {partiesLoading ? (
                    <p role="status">{copy.loading}</p>
                  ) : parties.length === 0 ? (
                    <p className="legal-empty">{copy.partiesEmpty}</p>
                  ) : (
                    <ul className="legal-list">
                      {parties.map((party) => (
                        <li key={party.id} className="legal-card">
                          <div className="legal-card-header">
                            <strong>
                              <bdi>{party.display_name}</bdi>
                            </strong>
                            <span
                              className="legal-badge"
                              data-role={party.party_role}
                            >
                              {copy.partyRoles[party.party_role]}
                            </span>
                          </div>
                          <dl className="legal-meta-grid">
                            {party.customer_id && (
                              <div>
                                <dt>{copy.partyCustomerLabel}</dt>
                                <dd>
                                  <bdi>
                                    {customerNameById.get(party.customer_id) ??
                                      party.customer_id}
                                  </bdi>
                                </dd>
                              </div>
                            )}
                            {party.contact_email && (
                              <div>
                                <dt>{copy.partyEmailLabel}</dt>
                                <dd dir="ltr">{party.contact_email}</dd>
                              </div>
                            )}
                            {party.contact_phone && (
                              <div>
                                <dt>{copy.partyPhoneLabel}</dt>
                                <dd dir="ltr">{party.contact_phone}</dd>
                              </div>
                            )}
                          </dl>
                          {canWrite && selected.status !== "archived" && (
                            <div className="legal-actions">
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() => {
                                  setEditingParty(party);
                                  setPartyRole(party.party_role);
                                  setPartyName(party.display_name);
                                  setPartyCustomerId(party.customer_id ?? "");
                                  setPartyEmail(party.contact_email);
                                  setPartyPhone(party.contact_phone);
                                }}
                              >
                                {copy.editBtn}
                              </button>
                              <button
                                type="button"
                                className="legal-danger-btn"
                                disabled={busy || !!deadline}
                                onClick={() => setRemovePartyTarget(party)}
                              >
                                {copy.removePartyBtn}
                              </button>
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {activeTab === "documents" && (
                <div role="tabpanel">
                  <WorkspaceCaseDocuments
                    locale={locale}
                    workspace={workspace}
                    caseId={selected.id}
                    caseArchived={selected.status === "archived"}
                    canWrite={canWrite}
                    isOwner={isOwner}
                    members={members}
                  />
                </div>
              )}

              {activeTab === "tasks" && (
                <div role="tabpanel">
                  <WorkspaceCaseTasks
                    locale={locale}
                    workspace={workspace}
                    caseId={selected.id}
                    caseArchived={selected.status === "archived"}
                    canWrite={canWrite}
                    members={members}
                  />
                </div>
              )}
            </article>
          )}

          <dialog
            ref={confirmDialogRef}
            className="legal-dialog"
            onCancel={() => setConfirmAction(null)}
          >
            {confirmAction && (
              <>
                <h3>
                  {confirmAction.action === "archive"
                    ? copy.confirmDialogs.archiveTitle
                    : copy.confirmDialogs.closeTitle}
                </h3>
                <p>
                  {confirmAction.action === "archive"
                    ? copy.confirmDialogs.archiveBody
                    : copy.confirmDialogs.closeBody}
                </p>
                <p>
                  <strong>
                    <bdi>{confirmAction.item.title}</bdi>
                  </strong>
                </p>
                <div className="legal-dialog-actions">
                  <button type="button" onClick={() => setConfirmAction(null)}>
                    {copy.confirmDialogs.cancel}
                  </button>
                  <button
                    type="button"
                    className={
                      confirmAction.action === "archive"
                        ? "legal-danger-btn"
                        : "legal-primary-btn"
                    }
                    disabled={busy}
                    onClick={() =>
                      void executeTransition(
                        confirmAction.item,
                        confirmAction.action,
                      )
                    }
                  >
                    {copy.confirmDialogs.confirm}
                  </button>
                </div>
              </>
            )}
          </dialog>

          <dialog
            ref={removePartyDialogRef}
            className="legal-dialog"
            onCancel={() => setRemovePartyTarget(null)}
          >
            <h3>{copy.confirmDialogs.removePartyTitle}</h3>
            <p>{copy.confirmDialogs.removePartyBody}</p>
            {removePartyTarget && (
              <p>
                <strong>
                  <bdi>{removePartyTarget.display_name}</bdi>
                </strong>
              </p>
            )}
            <div className="legal-dialog-actions">
              <button type="button" onClick={() => setRemovePartyTarget(null)}>
                {copy.confirmDialogs.cancel}
              </button>
              <button
                type="button"
                className="legal-danger-btn"
                disabled={busy}
                onClick={() =>
                  removePartyTarget && void handleRemoveParty(removePartyTarget)
                }
              >
                {copy.confirmDialogs.confirm}
              </button>
            </div>
          </dialog>
        </>
      )}
    </section>
  );
}
