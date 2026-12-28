import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { organizationMessages, type Locale } from "../i18n/messages";
import {
  archiveBranch,
  archiveDepartment,
  createBranch,
  createDepartment,
  listBranches,
  listDepartments,
  OrganizationApiError,
  orgLocalizedLabel,
  updateBranch,
  updateDepartment,
  type BranchRecord,
  type DepartmentRecord,
  type LocalizedName,
} from "./organizationApi";
import { extractCursorParam } from "./staffApi";

type ArchiveTarget =
  | { kind: "branch"; item: BranchRecord }
  | { kind: "department"; item: DepartmentRecord };

type PendingBranchCreate = {
  name: LocalizedName;
  code: string;
  key: string;
};

type PendingDeptCreate = {
  branch_id: string;
  name: LocalizedName;
  code: string;
  key: string;
};

function buildName(en: string, ar: string): LocalizedName {
  const result: LocalizedName = {};
  const trimmedEn = en.trim();
  const trimmedAr = ar.trim();
  if (trimmedEn) result.en = trimmedEn;
  if (trimmedAr) result.ar = trimmedAr;
  return result;
}

export function WorkspaceOrganization({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = organizationMessages[locale];
  const [branches, setBranches] = useState<BranchRecord[]>([]);
  const [branchesNext, setBranchesNext] = useState<string | null>(null);
  const [branchesPrev, setBranchesPrev] = useState<string | null>(null);
  const [branchCursor, setBranchCursor] = useState<string | null>(null);

  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);
  const [departmentsNext, setDepartmentsNext] = useState<string | null>(null);
  const [departmentsPrev, setDepartmentsPrev] = useState<string | null>(null);
  const [departmentCursor, setDepartmentCursor] = useState<string | null>(null);

  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  // Branch form state
  const [editingBranch, setEditingBranch] = useState<BranchRecord | null>(null);
  const [branchNameEn, setBranchNameEn] = useState("");
  const [branchNameAr, setBranchNameAr] = useState("");
  const [branchCode, setBranchCode] = useState("");
  const [branchAttempt, setBranchAttempt] =
    useState<PendingBranchCreate | null>(null);

  // Department form state
  const [editingDept, setEditingDept] = useState<DepartmentRecord | null>(null);
  const [deptBranchId, setDeptBranchId] = useState("");
  const [deptNameEn, setDeptNameEn] = useState("");
  const [deptNameAr, setDeptNameAr] = useState("");
  const [deptCode, setDeptCode] = useState("");
  const [deptAttempt, setDeptAttempt] = useState<PendingDeptCreate | null>(
    null,
  );

  // Archive dialog state
  const [archiveTarget, setArchiveTarget] = useState<ArchiveTarget | null>(
    null,
  );
  const archiveDialogRef = useRef<HTMLDialogElement>(null);
  const archiveKeyRef = useRef("");

  const notifyAuthorityLost = useCallback(() => {
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, []);

  const load = useCallback(
    async (
      options: {
        bCursor?: string | null;
        dCursor?: string | null;
        signal?: AbortSignal;
      } = {},
    ) => {
      setLoading(true);
      setLoadFailed(false);
      try {
        const [branchPage, deptPage] = await Promise.all([
          listBranches(locale, workspace, {
            limit: 10,
            cursor: options.bCursor ?? branchCursor,
            signal: options.signal,
          }),
          listDepartments(locale, workspace, {
            limit: 10,
            cursor: options.dCursor ?? departmentCursor,
            signal: options.signal,
          }),
        ]);
        if (options.signal?.aborted) return;
        setBranches(branchPage.results);
        setBranchesNext(extractCursorParam(branchPage.next));
        setBranchesPrev(extractCursorParam(branchPage.previous));
        setDepartments(deptPage.results);
        setDepartmentsNext(extractCursorParam(deptPage.next));
        setDepartmentsPrev(extractCursorParam(deptPage.previous));
      } catch (caught) {
        if (options.signal?.aborted) return;
        if (
          caught instanceof OrganizationApiError &&
          (caught.status === 401 || caught.status === 404)
        ) {
          notifyAuthorityLost();
          return;
        }
        setLoadFailed(true);
      } finally {
        if (!options.signal?.aborted) setLoading(false);
      }
    },
    [locale, workspace, branchCursor, departmentCursor, notifyAuthorityLost],
  );

  useEffect(() => {
    const controller = new AbortController();
    queueMicrotask(() => {
      if (!controller.signal.aborted) {
        void load({ signal: controller.signal });
      }
    });
    return () => controller.abort();
  }, [load]);

  function mapError(caught: unknown, archivingBranch = false): string {
    if (caught instanceof OrganizationApiError) {
      if (caught.code === "conflict") {
        return archivingBranch ? copy.branchArchiveBlocked : copy.conflictError;
      }
      if (caught.code === "validation_error") return copy.validationError;
      if (
        caught.code === "precondition_failed" ||
        caught.code === "precondition_required" ||
        caught.code === "invalid_state_transition"
      ) {
        return copy.staleError;
      }
      if (caught.code === "rate_limited") return copy.rateLimited;
    }
    return copy.unavailable;
  }

  function resetBranchForm() {
    setEditingBranch(null);
    setBranchNameEn("");
    setBranchNameAr("");
    setBranchCode("");
    setBranchAttempt(null);
  }

  function resetDeptForm() {
    setEditingDept(null);
    setDeptBranchId("");
    setDeptNameEn("");
    setDeptNameAr("");
    setDeptCode("");
    setDeptAttempt(null);
  }

  async function submitBranch(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setNotice("");
    const namePayload = buildName(branchNameEn, branchNameAr);
    const codePayload = branchCode.trim().toLowerCase();
    if (
      !editingBranch &&
      (Object.keys(namePayload).length === 0 || !codePayload)
    ) {
      setError(copy.validationError);
      return;
    }
    setBusy(true);
    try {
      if (editingBranch) {
        await updateBranch(
          locale,
          workspace,
          editingBranch.id,
          { name: namePayload, code: codePayload },
          `"v${editingBranch.version}"`,
          crypto.randomUUID(),
        );
        resetBranchForm();
        setNotice(copy.branchUpdated);
      } else {
        const command = branchAttempt ?? {
          name: namePayload,
          code: codePayload,
          key: crypto.randomUUID(),
        };
        setBranchAttempt(command);
        await createBranch(
          locale,
          workspace,
          { name: command.name, code: command.code },
          command.key,
        );
        resetBranchForm();
        setNotice(copy.branchCreated);
      }
      await load({ bCursor: null, dCursor: departmentCursor });
    } catch (caught) {
      if (
        caught instanceof OrganizationApiError &&
        (caught.status === 401 || caught.status === 404)
      ) {
        notifyAuthorityLost();
        return;
      }
      if (
        caught instanceof OrganizationApiError &&
        (caught.code === "validation_error" ||
          caught.code === "conflict" ||
          caught.code === "idempotency_key_reused")
      ) {
        setBranchAttempt(null);
      }
      setError(mapError(caught));
    } finally {
      setBusy(false);
    }
  }

  async function submitDepartment(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setNotice("");
    const namePayload = buildName(deptNameEn, deptNameAr);
    const codePayload = deptCode.trim().toLowerCase();
    if (
      !editingDept &&
      (!deptBranchId || Object.keys(namePayload).length === 0 || !codePayload)
    ) {
      setError(copy.validationError);
      return;
    }
    setBusy(true);
    try {
      if (editingDept) {
        await updateDepartment(
          locale,
          workspace,
          editingDept.id,
          { name: namePayload, code: codePayload },
          `"v${editingDept.version}"`,
          crypto.randomUUID(),
        );
        resetDeptForm();
        setNotice(copy.departmentUpdated);
      } else {
        const command = deptAttempt ?? {
          branch_id: deptBranchId,
          name: namePayload,
          code: codePayload,
          key: crypto.randomUUID(),
        };
        setDeptAttempt(command);
        await createDepartment(
          locale,
          workspace,
          {
            branch_id: command.branch_id,
            name: command.name,
            code: command.code,
          },
          command.key,
        );
        resetDeptForm();
        setNotice(copy.departmentCreated);
      }
      await load({ bCursor: branchCursor, dCursor: null });
    } catch (caught) {
      if (
        caught instanceof OrganizationApiError &&
        (caught.status === 401 || caught.status === 404)
      ) {
        notifyAuthorityLost();
        return;
      }
      if (
        caught instanceof OrganizationApiError &&
        (caught.code === "validation_error" ||
          caught.code === "conflict" ||
          caught.code === "idempotency_key_reused")
      ) {
        setDeptAttempt(null);
      }
      setError(mapError(caught));
    } finally {
      setBusy(false);
    }
  }

  function openArchiveDialog(target: ArchiveTarget) {
    setArchiveTarget(target);
    archiveKeyRef.current = crypto.randomUUID();
    setError("");
    setNotice("");
    archiveDialogRef.current?.showModal();
  }

  function closeArchiveDialog() {
    archiveDialogRef.current?.close();
    setArchiveTarget(null);
  }

  async function confirmArchive() {
    if (!archiveTarget || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    const target = archiveTarget;
    const key = archiveKeyRef.current || crypto.randomUUID();
    archiveDialogRef.current?.close();
    try {
      if (target.kind === "branch") {
        await archiveBranch(
          locale,
          workspace,
          target.item.id,
          key,
          `"v${target.item.version}"`,
        );
        setNotice(copy.branchArchived);
      } else {
        await archiveDepartment(
          locale,
          workspace,
          target.item.id,
          key,
          `"v${target.item.version}"`,
        );
        setNotice(copy.departmentArchived);
      }
      setArchiveTarget(null);
      await load();
    } catch (caught) {
      if (
        caught instanceof OrganizationApiError &&
        (caught.status === 401 || caught.status === 404)
      ) {
        notifyAuthorityLost();
        return;
      }
      setError(mapError(caught, target.kind === "branch"));
      setArchiveTarget(null);
    } finally {
      setBusy(false);
    }
  }

  const activeBranches = branches.filter((item) => item.status === "active");
  const branchNameById = (id: string) => {
    const found = branches.find((item) => item.id === id);
    return found ? orgLocalizedLabel(found.name, locale) || found.code : id;
  };

  return (
    <section
      className="workspace-organization"
      aria-labelledby="workspace-organization-heading"
    >
      <div className="profile-header">
        <h2 id="workspace-organization-heading">{copy.heading}</h2>
        <button
          type="button"
          disabled={loading || busy}
          onClick={() => void load()}
        >
          {copy.reload}
        </button>
      </div>

      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      {loading && <p role="status">{copy.loading}</p>}
      {loadFailed && !loading && <p role="alert">{copy.loadFailed}</p>}

      <h3>{copy.branchesHeading}</h3>
      {!loading && branches.length === 0 ? (
        <p>{copy.emptyBranches}</p>
      ) : (
        <ul className="location-list" aria-label={copy.branchesHeading}>
          {branches.map((branch) => (
            <li key={branch.id} className="location-card">
              <div className="location-card-header">
                <strong>
                  <bdi>{orgLocalizedLabel(branch.name, locale)}</bdi>
                </strong>
                <div className="location-badges">
                  <span className="location-badge">
                    <bdi dir="ltr">{branch.code}</bdi>
                  </span>
                  <span className="location-badge">
                    {branch.status === "active"
                      ? copy.statusActive
                      : copy.statusArchived}
                  </span>
                </div>
              </div>
              {branch.status === "active" && (
                <div className="registration-actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setEditingBranch(branch);
                      setBranchNameEn(branch.name.en ?? "");
                      setBranchNameAr(branch.name.ar ?? "");
                      setBranchCode(branch.code);
                      setBranchAttempt(null);
                    }}
                  >
                    {copy.edit}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      openArchiveDialog({ kind: "branch", item: branch })
                    }
                  >
                    {copy.archive}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {(branchesPrev !== null || branchesNext !== null) && (
        <div className="registration-actions">
          <button
            type="button"
            disabled={loading || branchesPrev === null}
            onClick={() => setBranchCursor(branchesPrev)}
          >
            {copy.previous}
          </button>
          <button
            type="button"
            disabled={loading || branchesNext === null}
            onClick={() => setBranchCursor(branchesNext)}
          >
            {copy.next}
          </button>
        </div>
      )}

      <form onSubmit={(event) => void submitBranch(event)} noValidate>
        <h4>{editingBranch ? copy.editBranch : copy.addBranch}</h4>
        <label>
          {copy.nameEn}
          <input
            dir="ltr"
            lang="en"
            disabled={busy || !!branchAttempt}
            value={branchNameEn}
            onChange={(event) => setBranchNameEn(event.target.value)}
          />
        </label>
        <label>
          {copy.nameAr}
          <input
            dir="rtl"
            lang="ar"
            disabled={busy || !!branchAttempt}
            value={branchNameAr}
            onChange={(event) => setBranchNameAr(event.target.value)}
          />
        </label>
        <label>
          {copy.code}
          <input
            dir="ltr"
            disabled={busy || !!branchAttempt}
            value={branchCode}
            onChange={(event) => setBranchCode(event.target.value)}
          />
        </label>
        <p className="profile-hint">{copy.codeHint}</p>
        <div className="registration-actions">
          <button type="submit" disabled={busy}>
            {busy
              ? copy.saving
              : editingBranch
                ? copy.saveBranch
                : copy.createBranch}
          </button>
          {(editingBranch || branchAttempt) && (
            <button type="button" disabled={busy} onClick={resetBranchForm}>
              {copy.cancel}
            </button>
          )}
        </div>
      </form>

      <h3>{copy.departmentsHeading}</h3>
      {!loading && departments.length === 0 ? (
        <p>{copy.emptyDepartments}</p>
      ) : (
        <ul className="location-list" aria-label={copy.departmentsHeading}>
          {departments.map((dept) => (
            <li key={dept.id} className="location-card">
              <div className="location-card-header">
                <strong>
                  <bdi>{orgLocalizedLabel(dept.name, locale)}</bdi>
                </strong>
                <div className="location-badges">
                  <span className="location-badge">
                    <bdi dir="ltr">{dept.code}</bdi>
                  </span>
                  <span className="location-badge">
                    {copy.scopeBranch}:{" "}
                    <bdi>{branchNameById(dept.branch_id)}</bdi>
                  </span>
                  <span className="location-badge">
                    {dept.status === "active"
                      ? copy.statusActive
                      : copy.statusArchived}
                  </span>
                </div>
              </div>
              {dept.status === "active" && (
                <div className="registration-actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setEditingDept(dept);
                      setDeptBranchId(dept.branch_id);
                      setDeptNameEn(dept.name.en ?? "");
                      setDeptNameAr(dept.name.ar ?? "");
                      setDeptCode(dept.code);
                      setDeptAttempt(null);
                    }}
                  >
                    {copy.edit}
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      openArchiveDialog({ kind: "department", item: dept })
                    }
                  >
                    {copy.archive}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {(departmentsPrev !== null || departmentsNext !== null) && (
        <div className="registration-actions">
          <button
            type="button"
            disabled={loading || departmentsPrev === null}
            onClick={() => setDepartmentCursor(departmentsPrev)}
          >
            {copy.previous}
          </button>
          <button
            type="button"
            disabled={loading || departmentsNext === null}
            onClick={() => setDepartmentCursor(departmentsNext)}
          >
            {copy.next}
          </button>
        </div>
      )}

      {activeBranches.length > 0 && (
        <form onSubmit={(event) => void submitDepartment(event)} noValidate>
          <h4>{editingDept ? copy.editDepartment : copy.addDepartment}</h4>
          {!editingDept && (
            <label>
              {copy.branch}
              <select
                disabled={busy || !!deptAttempt}
                value={deptBranchId}
                onChange={(event) => setDeptBranchId(event.target.value)}
              >
                <option value="">{copy.selectBranch}</option>
                {activeBranches.map((branch) => (
                  <option key={branch.id} value={branch.id}>
                    {orgLocalizedLabel(branch.name, locale) || branch.code}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            {copy.nameEn}
            <input
              dir="ltr"
              lang="en"
              disabled={busy || !!deptAttempt}
              value={deptNameEn}
              onChange={(event) => setDeptNameEn(event.target.value)}
            />
          </label>
          <label>
            {copy.nameAr}
            <input
              dir="rtl"
              lang="ar"
              disabled={busy || !!deptAttempt}
              value={deptNameAr}
              onChange={(event) => setDeptNameAr(event.target.value)}
            />
          </label>
          <label>
            {copy.code}
            <input
              dir="ltr"
              disabled={busy || !!deptAttempt}
              value={deptCode}
              onChange={(event) => setDeptCode(event.target.value)}
            />
          </label>
          <p className="profile-hint">{copy.codeHint}</p>
          <div className="registration-actions">
            <button type="submit" disabled={busy}>
              {busy
                ? copy.saving
                : editingDept
                  ? copy.saveDepartment
                  : copy.createDepartment}
            </button>
            {(editingDept || deptAttempt) && (
              <button type="button" disabled={busy} onClick={resetDeptForm}>
                {copy.cancel}
              </button>
            )}
          </div>
        </form>
      )}

      <dialog
        ref={archiveDialogRef}
        aria-labelledby="org-archive-title"
        aria-describedby="org-archive-description"
        onCancel={() => setArchiveTarget(null)}
      >
        <h2 id="org-archive-title">
          {archiveTarget?.kind === "branch"
            ? copy.confirmArchiveBranchTitle
            : copy.confirmArchiveDepartmentTitle}
        </h2>
        <p id="org-archive-description">
          {archiveTarget?.kind === "branch"
            ? copy.confirmArchiveBranchBody
            : copy.confirmArchiveDepartmentBody}
        </p>
        <div className="registration-actions">
          <button type="button" onClick={closeArchiveDialog}>
            {copy.cancel}
          </button>
          <button type="button" onClick={() => void confirmArchive()}>
            {copy.confirmArchive}
          </button>
        </div>
      </dialog>
    </section>
  );
}
