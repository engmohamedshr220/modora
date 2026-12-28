import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
} from "react";
import { legalDocumentsMessages, type Locale } from "../i18n/messages";
import {
  ALLOWED_DOCUMENT_ACCEPT,
  archiveCaseDocument,
  DOCUMENT_GRANT_PERMISSIONS,
  DOCUMENT_STATUSES,
  DOCUMENT_VISIBILITIES,
  downloadCaseDocument,
  getCaseDocument,
  grantDocumentAccess,
  LegalDocumentsApiError,
  listCaseDocuments,
  listDocumentGrants,
  revokeDocumentAccess,
  uploadCaseDocument,
  validateDocumentFile,
  type CaseDocument,
  type CaseDocumentGrant,
  type DocumentGrantPermission,
  type DocumentStatus,
  type DocumentVisibility,
} from "./legalDocumentsApi";
import type { Membership } from "./staffApi";

function formatFileSize(bytes: number, locale: Locale): string {
  const numFmt = new Intl.NumberFormat(
    locale === "ar" ? "ar-EG-u-nu-latn" : "en-US",
    { maximumFractionDigits: 1 },
  );
  if (bytes < 1024) return `${numFmt.format(bytes)} B`;
  if (bytes < 1024 * 1024) return `${numFmt.format(bytes / 1024)} KB`;
  return `${numFmt.format(bytes / (1024 * 1024))} MB`;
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

function mapDocError(
  error: unknown,
  copy:
    | (typeof legalDocumentsMessages)["en"]
    | (typeof legalDocumentsMessages)["ar"],
): string {
  if (error instanceof LegalDocumentsApiError) {
    if (error.code === "permission_denied") return copy.errors.denied;
    if (
      error.code === "precondition_failed" ||
      error.code === "precondition_required" ||
      error.code === "stale_version"
    )
      return copy.errors.stale;
    if (error.code === "invalid_state_transition")
      return copy.errors.invalidState;
    if (error.code === "payload_too_large") return copy.errors.tooLarge;
    if (error.code === "unsupported_media_type")
      return copy.errors.unsupportedType;
    if (error.code === "validation_error") return copy.errors.validation;
    if (error.code === "rate_limited") return copy.errors.limited;
    if (error.code === "service_unavailable") return copy.errors.unavailable;
  }
  return copy.errors.failed;
}

export function WorkspaceCaseDocuments({
  locale,
  workspace,
  caseId,
  caseArchived = false,
  canWrite = true,
  isOwner = false,
  members = [],
}: {
  locale: Locale;
  workspace: string;
  caseId: string;
  caseArchived?: boolean;
  canWrite?: boolean;
  isOwner?: boolean;
  members?: Membership[];
}) {
  const copy = legalDocumentsMessages[locale];
  const [docs, setDocs] = useState<CaseDocument[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<Array<string | null>>([]);
  const [currentCursor, setCurrentCursor] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<"" | DocumentStatus>("");
  const [revision, setRevision] = useState(0);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Upload form
  const [title, setTitle] = useState("");
  const [visibility, setVisibility] =
    useState<DocumentVisibility>("restricted");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [pendingUpload, setPendingUpload] = useState<{
    file: File;
    title: string;
    visibility: DocumentVisibility;
    key: string;
  } | null>(null);

  // Archive dialog
  const [archiveTarget, setArchiveTarget] = useState<CaseDocument | null>(null);
  const archiveDialogRef = useRef<HTMLDialogElement>(null);

  // Grants dialog
  const [grantsTarget, setGrantsTarget] = useState<CaseDocument | null>(null);
  const [grants, setGrants] = useState<CaseDocumentGrant[]>([]);
  const [grantsLoading, setGrantsLoading] = useState(false);
  const [grantsError, setGrantsError] = useState<string | null>(null);
  const [grantAccountId, setGrantAccountId] = useState("");
  const [grantPermission, setGrantPermission] =
    useState<DocumentGrantPermission>("read");
  const grantsDialogRef = useRef<HTMLDialogElement>(null);

  const generation = useRef(0);
  const alive = useRef(true);

  const concealAll = useCallback(() => {
    generation.current += 1;
    setDocs([]);
    setNextCursor(null);
    setCursorHistory([]);
    setCurrentCursor(null);
    setPendingUpload(null);
    setArchiveTarget(null);
    setGrantsTarget(null);
    setGrants([]);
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
    const dialog = archiveDialogRef.current;
    if (!dialog) return;
    if (archiveTarget && !dialog.open) dialog.showModal();
    if (!archiveTarget && dialog.open) dialog.close();
  }, [archiveTarget]);

  useEffect(() => {
    const dialog = grantsDialogRef.current;
    if (!dialog) return;
    if (grantsTarget && !dialog.open) dialog.showModal();
    if (!grantsTarget && dialog.open) dialog.close();
  }, [grantsTarget]);

  const handleFatal = useCallback(
    (error: unknown, isDocScoped = false): boolean => {
      if (error instanceof LegalDocumentsApiError) {
        if (
          error.status === 401 ||
          error.code === "authentication_required" ||
          (!isDocScoped &&
            (error.status === 403 || error.code === "permission_denied"))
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
    void listCaseDocuments(locale, workspace, caseId, {
      status: filterStatus || undefined,
      limit: 20,
      cursor: currentCursor,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setDocs(page.items);
        setNextCursor(page.next_cursor);
        setErrorMsg(null);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setLoading(false);
        if (!handleFatal(error, false)) {
          setErrorMsg(mapDocError(error, copy));
        }
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    caseId,
    filterStatus,
    currentCursor,
    revision,
    handleFatal,
    copy,
  ]);

  const refreshList = useCallback(() => {
    setCursorHistory([]);
    setCurrentCursor(null);
    setRevision((v) => v + 1);
  }, []);

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    setPendingUpload(null);
    setFileError(null);
    const file = event.target.files?.[0] ?? null;
    setSelectedFile(file);
    if (!file) return;
    const problem = validateDocumentFile(file);
    if (problem === "empty") setFileError(copy.fileEmptyError);
    else if (problem === "too_large") setFileError(copy.fileTooLargeError);
    else if (problem === "unsupported_type")
      setFileError(copy.fileUnsupportedError);
  }

  async function executeUpload(attempt: {
    file: File;
    title: string;
    visibility: DocumentVisibility;
    key: string;
  }) {
    if (busy || deadline || caseArchived) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setPendingUpload(attempt);
    try {
      const result = await uploadCaseDocument(
        locale,
        workspace,
        caseId,
        {
          file: attempt.file,
          title: attempt.title,
          visibility: attempt.visibility,
        },
        { idempotencyKey: attempt.key },
      );
      if (!alive.current) return;
      setPendingUpload(null);
      setTitle("");
      setVisibility("restricted");
      setSelectedFile(null);
      setFileError(null);
      if (fileInputRef.current) fileInputRef.current.value = "";
      setNotice(result.replayed ? copy.replayedNotice : copy.uploadedNotice);
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof LegalDocumentsApiError &&
        (error.code === "rate_limited" ||
          error.code === "service_unavailable" ||
          error.code === "idempotency_in_progress" ||
          error.code === "transport_error")
      ) {
        if (error.retryAfter > 0) {
          setDeadline(Date.now() + error.retryAfter * 1000);
        }
        setErrorMsg(mapDocError(error, copy));
        return;
      }
      setPendingUpload(null);
      if (!handleFatal(error, true)) {
        setErrorMsg(mapDocError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  function handleUploadSubmit(event: FormEvent) {
    event.preventDefault();
    if (pendingUpload) {
      void executeUpload(pendingUpload);
      return;
    }
    const trimmed = title.trim();
    if (!trimmed || !selectedFile) {
      setErrorMsg(copy.invalidUploadForm);
      return;
    }
    const problem = validateDocumentFile(selectedFile);
    if (problem) {
      setFileError(
        problem === "empty"
          ? copy.fileEmptyError
          : problem === "too_large"
            ? copy.fileTooLargeError
            : copy.fileUnsupportedError,
      );
      return;
    }
    void executeUpload({
      file: selectedFile,
      title: trimmed,
      visibility,
      key: crypto.randomUUID(),
    });
  }

  async function handleDownload(doc: CaseDocument) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const blob = await downloadCaseDocument(
        locale,
        workspace,
        caseId,
        doc.id,
      );
      if (!alive.current) return;
      const objectUrl = URL.createObjectURL(blob);
      try {
        const anchor = document.createElement("a");
        anchor.href = objectUrl;
        anchor.download = doc.filename || "document";
        anchor.rel = "noopener";
        document.body.appendChild(anchor);
        anchor.click();
        document.body.removeChild(anchor);
      } finally {
        URL.revokeObjectURL(objectUrl);
      }
      setNotice(copy.downloadedNotice);
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof LegalDocumentsApiError &&
        error.code === "permission_denied"
      ) {
        setErrorMsg(copy.errors.denied);
        refreshList();
        return;
      }
      if (!handleFatal(error, true)) {
        setErrorMsg(mapDocError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleArchiveConfirm(doc: CaseDocument) {
    if (busy || deadline) return;
    setArchiveTarget(null);
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const fresh = await getCaseDocument(locale, workspace, caseId, doc.id);
      await archiveCaseDocument(locale, workspace, caseId, doc.id, fresh.etag);
      if (!alive.current) return;
      setNotice(copy.archivedNotice);
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof LegalDocumentsApiError &&
        (error.code === "precondition_failed" ||
          error.code === "precondition_required" ||
          error.code === "stale_version" ||
          error.code === "invalid_state_transition")
      ) {
        refreshList();
      }
      if (!handleFatal(error, true)) {
        setErrorMsg(mapDocError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function openGrants(doc: CaseDocument) {
    setGrantsTarget(doc);
    setGrants([]);
    setGrantsError(null);
    setGrantAccountId("");
    setGrantPermission("read");
    setGrantsLoading(true);
    try {
      const rows = await listDocumentGrants(locale, workspace, caseId, doc.id);
      if (!alive.current) return;
      setGrants(rows);
    } catch (error) {
      if (!alive.current) return;
      setGrants([]);
      if (!handleFatal(error, true)) {
        setGrantsError(mapDocError(error, copy));
      }
    } finally {
      if (alive.current) setGrantsLoading(false);
    }
  }

  async function handleAddGrant(event: FormEvent) {
    event.preventDefault();
    if (!grantsTarget || !grantAccountId.trim() || busy) return;
    setBusy(true);
    setGrantsError(null);
    setNotice(null);
    try {
      const created = await grantDocumentAccess(
        locale,
        workspace,
        caseId,
        grantsTarget.id,
        {
          account_id: grantAccountId.trim(),
          permission: grantPermission,
        },
      );
      if (!alive.current) return;
      setGrants((prev) => [...prev, created]);
      setGrantAccountId("");
      setNotice(copy.grantAddedNotice);
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error, true)) {
        setGrantsError(mapDocError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleRevokeGrant(grantId: string) {
    if (!grantsTarget || busy) return;
    setBusy(true);
    setGrantsError(null);
    setNotice(null);
    try {
      await revokeDocumentAccess(
        locale,
        workspace,
        caseId,
        grantsTarget.id,
        grantId,
      );
      if (!alive.current) return;
      setGrants((prev) => prev.filter((row) => row.id !== grantId));
      setNotice(copy.grantRevokedNotice);
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error, true)) {
        setGrantsError(mapDocError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  const eligibleStaff = members.filter(
    (m) => m.status === "active" && m.role !== "owner",
  );
  const memberEmailByAccountId = new Map(
    members.map((m) => [m.user_id, m.user_email]),
  );

  return (
    <section
      className="workspace-case-documents"
      aria-labelledby={`case-docs-heading-${caseId}`}
    >
      <div className="legal-header">
        <div>
          <h3 id={`case-docs-heading-${caseId}`}>{copy.heading}</h3>
          <p className="profile-hint">{copy.subheading}</p>
        </div>
        <button type="button" onClick={refreshList} disabled={busy}>
          {copy.reload}
        </button>
      </div>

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

      {pendingUpload && !busy && (
        <div className="legal-actions">
          <button
            type="button"
            className="legal-primary-btn"
            disabled={!!deadline}
            onClick={() => void executeUpload(pendingUpload)}
          >
            {copy.retryBtn}
          </button>
          <button
            type="button"
            onClick={() => {
              setPendingUpload(null);
              setErrorMsg(null);
            }}
          >
            {copy.discardBtn}
          </button>
        </div>
      )}

      {canWrite && !caseArchived && (
        <form className="legal-panel" onSubmit={handleUploadSubmit} noValidate>
          <h4>{copy.uploadHeading}</h4>
          <div className="legal-form-grid">
            <label>
              {copy.titleLabel}
              <input
                maxLength={160}
                value={title}
                disabled={busy}
                onChange={(event) => {
                  setPendingUpload(null);
                  setTitle(event.target.value);
                }}
              />
            </label>
            <label>
              {copy.visibilityLabel}
              <select
                value={visibility}
                disabled={busy}
                onChange={(event) => {
                  setPendingUpload(null);
                  setVisibility(event.target.value as DocumentVisibility);
                }}
              >
                {DOCUMENT_VISIBILITIES.map((vis) => (
                  <option key={vis} value={vis}>
                    {copy.visibilities[vis]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {copy.fileLabel}
              <input
                ref={fileInputRef}
                type="file"
                accept={ALLOWED_DOCUMENT_ACCEPT}
                disabled={busy}
                onChange={onFileChange}
              />
            </label>
          </div>
          {selectedFile && !fileError && (
            <p className="profile-hint">
              {copy.selectedFileHint} <bdi dir="ltr">{selectedFile.name}</bdi> (
              <span dir="ltr">{formatFileSize(selectedFile.size, locale)}</span>
              )
            </p>
          )}
          {fileError && (
            <p className="legal-error" role="alert">
              {fileError}
            </p>
          )}
          <div className="legal-actions">
            <button
              type="submit"
              className="legal-primary-btn"
              disabled={busy || !!deadline || !!fileError}
            >
              {copy.uploadBtn}
            </button>
          </div>
        </form>
      )}

      <div className="legal-filters">
        <label>
          {copy.filterStatus}
          <select
            value={filterStatus}
            onChange={(event) => {
              setFilterStatus(event.target.value as "" | DocumentStatus);
              setCursorHistory([]);
              setCurrentCursor(null);
            }}
          >
            <option value="">{copy.filterAll}</option>
            {DOCUMENT_STATUSES.map((st) => (
              <option key={st} value={st}>
                {copy.statuses[st]}
              </option>
            ))}
          </select>
        </label>
      </div>

      {loading ? (
        <p role="status">{copy.loading}</p>
      ) : docs.length === 0 ? (
        <p className="legal-empty">{copy.empty}</p>
      ) : (
        <ul className="legal-list">
          {docs.map((doc) => (
            <li key={doc.id} className="legal-card">
              <div className="legal-card-header">
                <strong>
                  <bdi>{doc.title}</bdi>
                </strong>
                <div className="legal-actions">
                  <span
                    className="legal-badge"
                    data-visibility={doc.visibility}
                  >
                    {copy.visibilityBadges[doc.visibility]}
                  </span>
                  <span className="legal-badge" data-status={doc.status}>
                    {copy.statuses[doc.status]}
                  </span>
                </div>
              </div>
              <dl className="legal-meta-grid">
                <div>
                  <dt>{copy.sizeLabel}</dt>
                  <dd dir="ltr">{formatFileSize(doc.size_bytes, locale)}</dd>
                </div>
                <div>
                  <dt>{copy.shaLabel}</dt>
                  <dd>
                    <code dir="ltr">{doc.sha256_digest.slice(0, 12)}…</code>
                  </dd>
                </div>
                <div>
                  <dt>{copy.filenameLabel}</dt>
                  <dd>
                    <bdi dir="ltr">{doc.filename}</bdi>
                  </dd>
                </div>
                <div>
                  <dt>{copy.uploadedAtLabel}</dt>
                  <dd>
                    <time dateTime={doc.created_at} dir="ltr">
                      {formatDateTime(doc.created_at, locale)}
                    </time>
                  </dd>
                </div>
              </dl>
              <div className="legal-actions">
                {doc.status === "active" && (
                  <button
                    type="button"
                    disabled={busy || !!deadline}
                    onClick={() => void handleDownload(doc)}
                  >
                    {copy.downloadBtn}
                  </button>
                )}
                {(isOwner || canWrite) &&
                  doc.visibility === "restricted" &&
                  doc.status === "active" && (
                    <button
                      type="button"
                      disabled={busy || !!deadline}
                      onClick={() => void openGrants(doc)}
                    >
                      {copy.grantsBtn}
                    </button>
                  )}
                {canWrite && doc.status === "active" && !caseArchived && (
                  <button
                    type="button"
                    className="legal-danger-btn"
                    disabled={busy || !!deadline}
                    onClick={() => setArchiveTarget(doc)}
                  >
                    {copy.archiveBtn}
                  </button>
                )}
              </div>
            </li>
          ))}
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

      <dialog
        ref={archiveDialogRef}
        className="legal-dialog"
        onCancel={() => setArchiveTarget(null)}
      >
        <h3>{copy.archiveDialogTitle}</h3>
        <p>{copy.archiveDialogBody}</p>
        {archiveTarget && (
          <p>
            <strong>
              <bdi>{archiveTarget.title}</bdi>
            </strong>
          </p>
        )}
        <div className="legal-dialog-actions">
          <button type="button" onClick={() => setArchiveTarget(null)}>
            {copy.cancelBtn}
          </button>
          <button
            type="button"
            className="legal-danger-btn"
            disabled={busy}
            onClick={() =>
              archiveTarget && void handleArchiveConfirm(archiveTarget)
            }
          >
            {copy.confirmBtn}
          </button>
        </div>
      </dialog>

      <dialog
        ref={grantsDialogRef}
        className="legal-dialog"
        onCancel={() => setGrantsTarget(null)}
      >
        <h3>
          {copy.grantsDialogTitle}
          {grantsTarget ? (
            <>
              {" — "}
              <bdi>{grantsTarget.title}</bdi>
            </>
          ) : null}
        </h3>
        <p className="profile-hint">{copy.grantsDialogHint}</p>
        {grantsError && (
          <p className="legal-error" role="alert">
            {grantsError}
          </p>
        )}
        {grantsLoading ? (
          <p role="status">{copy.loading}</p>
        ) : grants.length === 0 ? (
          <p className="legal-empty">{copy.grantsEmpty}</p>
        ) : (
          <ul className="legal-list">
            {grants.map((grant) => (
              <li key={grant.id} className="legal-card">
                <div className="legal-card-header">
                  <span dir="ltr">
                    {memberEmailByAccountId.get(grant.account_id) ??
                      grant.account_id}
                  </span>
                  <span
                    className="legal-badge"
                    data-permission={grant.permission}
                  >
                    {copy.grantPermissions[grant.permission]}
                  </span>
                </div>
                <div className="legal-actions">
                  <button
                    type="button"
                    className="legal-danger-btn"
                    disabled={busy}
                    onClick={() => void handleRevokeGrant(grant.id)}
                  >
                    {copy.grantRevokeBtn}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
        <form onSubmit={handleAddGrant} className="legal-panel">
          <div className="legal-form-grid">
            <label>
              {copy.grantAccountLabel}
              {eligibleStaff.length > 0 ? (
                <select
                  value={grantAccountId}
                  disabled={busy}
                  onChange={(event) => setGrantAccountId(event.target.value)}
                >
                  <option value="">{copy.grantAccountLabel}</option>
                  {eligibleStaff.map((member) => (
                    <option key={member.user_id} value={member.user_id}>
                      {member.user_email}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  dir="ltr"
                  value={grantAccountId}
                  disabled={busy}
                  onChange={(event) => setGrantAccountId(event.target.value)}
                />
              )}
            </label>
            <label>
              {copy.grantPermissionLabel}
              <select
                value={grantPermission}
                disabled={busy}
                onChange={(event) =>
                  setGrantPermission(
                    event.target.value as DocumentGrantPermission,
                  )
                }
              >
                {DOCUMENT_GRANT_PERMISSIONS.map((perm) => (
                  <option key={perm} value={perm}>
                    {copy.grantPermissions[perm]}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="legal-actions">
            <button
              type="submit"
              className="legal-primary-btn"
              disabled={busy || !grantAccountId.trim()}
            >
              {copy.grantAddBtn}
            </button>
          </div>
        </form>
        <div className="legal-dialog-actions">
          <button type="button" onClick={() => setGrantsTarget(null)}>
            {copy.closeDialogBtn}
          </button>
        </div>
      </dialog>
    </section>
  );
}
