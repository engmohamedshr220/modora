import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { dealMessages, type Locale } from "../i18n/messages";
import { getLead, LeadError } from "./leadApi";
import { DealFollowUps } from "./WorkspaceFollowUps";
import {
  convertLead,
  cursorFromLink,
  DealError,
  getActivity,
  getDeal,
  getPipeline,
  listDeals,
  moveDeal,
  putPipeline,
  type Activity,
  type Deal,
  type Pipeline,
  type Stage,
} from "./dealApi";

type Props = {
  locale: Locale;
  workspace: string;
  timeZone: string;
  canWrite: boolean;
  canConfigure?: boolean;
  actorMembershipId?: string;
};
type StageDraft = Stage & { persisted: boolean };
const denied = (e: unknown) =>
  e instanceof DealError &&
  [
    "authentication_required",
    "permission_denied",
    "entitlement_required",
    "not_found",
  ].includes(e.code);
const stageLabel = (stage: Stage, locale: Locale) =>
  locale === "ar" ? stage.label_ar : stage.label_en;

export function LeadDeal({
  locale,
  workspace,
  leadId,
  canWrite,
}: Pick<Props, "locale" | "workspace" | "canWrite"> & { leadId: string }) {
  const c = dealMessages[locale];
  const [related, setRelated] = useState<string | null>(null);
  const [checked, setChecked] = useState(false);
  const [title, setTitle] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const attempt = useRef<{ title: string; key: string } | null>(null);
  const epoch = useRef(0);
  useEffect(() => {
    const controller = new AbortController();
    const generation = epoch.current + 1;
    epoch.current = generation;
    void getLead(locale, workspace, leadId, controller.signal)
      .then((result) => {
        if (epoch.current === generation) {
          setRelated(result.relatedDealId);
          setChecked(true);
        }
      })
      .catch((error: unknown) => {
        if (epoch.current !== generation) return;
        setChecked(false);
        if (
          error instanceof LeadError &&
          [
            "authentication_required",
            "permission_denied",
            "entitlement_required",
            "not_found",
          ].includes(error.code)
        )
          window.dispatchEvent(new Event("workspace-authority-lost"));
      });
    return () => {
      if (epoch.current === generation) epoch.current = generation + 1;
      controller.abort();
    };
  }, [locale, workspace, leadId]);
  useEffect(() => {
    const lost = () => {
      ++epoch.current;
      setRelated(null);
      setChecked(false);
      setTitle("");
      attempt.current = null;
    };
    window.addEventListener("workspace-authority-lost", lost);
    return () => window.removeEventListener("workspace-authority-lost", lost);
  }, []);
  async function convert(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const generation = epoch.current;
    const controller = new AbortController();
    const key =
      attempt.current?.title === title
        ? attempt.current.key
        : crypto.randomUUID();
    attempt.current = { title, key };
    setBusy(true);
    setError("");
    try {
      const result = await convertLead(
        locale,
        workspace,
        leadId,
        title,
        key,
        controller.signal,
      );
      if (generation !== epoch.current) return;
      setRelated(result.data.id);
      attempt.current = null;
      window.dispatchEvent(new Event("deals-changed"));
    } catch (e) {
      if (generation !== epoch.current) return;
      if (denied(e)) {
        setChecked(false);
        window.dispatchEvent(new Event("workspace-authority-lost"));
      } else
        setError(
          e instanceof DealError && e.code === "precondition_failed"
            ? c.stale
            : c.invalid,
        );
    } finally {
      if (generation === epoch.current) setBusy(false);
    }
  }
  if (!checked) return null;
  return related ? (
    <button
      type="button"
      onClick={() =>
        window.dispatchEvent(
          new CustomEvent("open-workspace-deal", { detail: related }),
        )
      }
    >
      {c.related}
    </button>
  ) : canWrite ? (
    <form onSubmit={convert}>
      <label>
        {c.title}
        <input
          required
          maxLength={160}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <button disabled={busy}>{c.convert}</button>
      {error && <p role="alert">{error}</p>}
    </form>
  ) : null;
}

export function WorkspaceDeals({
  locale,
  workspace,
  timeZone,
  canWrite,
  canConfigure = false,
  actorMembershipId,
}: Props) {
  const c = dealMessages[locale];
  const [pipeline, setPipeline] = useState<Pipeline | null>(null);
  const [pipelineTag, setPipelineTag] = useState<string | null>(null);
  const [stages, setStages] = useState<StageDraft[]>([]);
  const [deals, setDeals] = useState<Deal[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<Deal | null>(null);
  const [tag, setTag] = useState<string | null>(null);
  const [target, setTarget] = useState("");
  const [activity, setActivity] = useState<Activity[]>([]);
  const [activityNext, setActivityNext] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [editing, setEditing] = useState(false);
  const [editTag, setEditTag] = useState<string | null>(null);
  const [pipelineConflict, setPipelineConflict] = useState(false);
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const authorityEpoch = useRef(0);
  const detailGeneration = useRef(0);
  const detailScope = useRef(0);
  const detailRequest = useRef<AbortController | null>(null);
  const mutationRequests = useRef(new Set<AbortController>());
  const hasRead = useRef(false);
  const moveAttempt = useRef<{ fingerprint: string; key: string } | null>(null);
  const pipelineAttempt = useRef<{
    fingerprint: string;
    key: string;
  } | null>(null);
  const inFlightPages = useRef(new Set<string>());
  const keyFor = (
    attempt: { current: { fingerprint: string; key: string } | null },
    fingerprint: string,
  ) => {
    if (attempt.current?.fingerprint !== fingerprint)
      attempt.current = { fingerprint, key: crypto.randomUUID() };
    return attempt.current.key;
  };
  const clear = useCallback(() => {
    ++authorityEpoch.current;
    ++generation.current;
    ++detailGeneration.current;
    detailRequest.current?.abort();
    detailRequest.current = null;
    setPipeline(null);
    setPipelineTag(null);
    setStages([]);
    setDeals([]);
    setSelected(null);
    setTag(null);
    setActivity([]);
    setNext(null);
    setActivityNext(null);
    setEditing(false);
    setEditTag(null);
    setPipelineConflict(false);
    moveAttempt.current = null;
    pipelineAttempt.current = null;
    inFlightPages.current.clear();
  }, []);
  const handleError = useCallback(
    (e: unknown) => {
      if (denied(e)) {
        const revalidate =
          hasRead.current ||
          (e instanceof DealError && e.code === "authentication_required");
        clear();
        setError(c.denied);
        if (revalidate)
          window.dispatchEvent(new Event("workspace-authority-lost"));
      } else if (e instanceof DealError && e.code === "precondition_failed")
        setError(c.stale);
      else if (e instanceof DealError && e.code === "stage_occupied")
        setError(`${c.occupied} ${e.stageCode ?? ""}`);
      else setError(c.invalid);
    },
    [c, clear],
  );
  useEffect(() => {
    const controller = new AbortController();
    const epoch = generation.current + 1;
    generation.current = epoch;
    void Promise.all([
      getPipeline(locale, workspace, controller.signal),
      listDeals(locale, workspace, filter, null, controller.signal),
    ])
      .then(([p, d]) => {
        if (epoch !== generation.current) return;
        if (
          !p.data ||
          !Number.isInteger(p.data.version) ||
          !Array.isArray(p.data.stages) ||
          !d.data ||
          !Array.isArray(d.data.results)
        ) {
          throw new DealError("transport_error", 200);
        }
        hasRead.current = true;
        setPipeline(p.data);
        setPipelineTag(p.etag);
        if (!editing)
          setStages(
            p.data.stages
              .filter((s) => s.kind === "open")
              .map((s) => ({ ...s, persisted: true })),
          );
        setDeals(d.data.results);
        setNext(d.data.next);
      })
      .catch((e: unknown) => {
        if (!controller.signal.aborted && epoch === generation.current)
          handleError(e);
      });
    return () => {
      if (generation.current === epoch) generation.current = epoch + 1;
      controller.abort();
    };
  }, [locale, workspace, filter, refresh, handleError, editing]);
  useEffect(() => {
    const onLost = () => {
      clear();
      setError(c.denied);
    };
    window.addEventListener("workspace-authority-lost", onLost);
    return () => window.removeEventListener("workspace-authority-lost", onLost);
  }, [clear, c.denied]);
  const open = useCallback(
    async (id: string) => {
      detailRequest.current?.abort();
      const epoch = ++detailGeneration.current;
      const scope = detailScope.current;
      const controller = new AbortController();
      detailRequest.current = controller;
      setSelected(null);
      setActivity([]);
      setTag(null);
      setError("");
      try {
        const [d, a] = await Promise.all([
          getDeal(locale, workspace, id, controller.signal),
          getActivity(locale, workspace, id, null, controller.signal),
        ]);
        if (epoch !== detailGeneration.current || scope !== detailScope.current)
          return;
        setSelected(d.data);
        setTag(d.etag);
        setTarget(d.data.stage_code);
        setActivity(a.data.results);
        setActivityNext(a.data.next);
      } catch (e) {
        if (
          epoch === detailGeneration.current &&
          scope === detailScope.current &&
          !controller.signal.aborted
        )
          handleError(e);
      } finally {
        if (detailRequest.current === controller) detailRequest.current = null;
      }
    },
    [locale, workspace, handleError],
  );
  useEffect(() => {
    const scope = detailScope.current;
    const listener = (event: Event) => {
      const id = (event as CustomEvent<unknown>).detail;
      if (typeof id === "string") void open(id);
    };
    window.addEventListener("open-workspace-deal", listener);
    return () => {
      if (detailScope.current === scope) detailScope.current = scope + 1;
      detailRequest.current?.abort();
      detailRequest.current = null;
      window.removeEventListener("open-workspace-deal", listener);
    };
  }, [open]);
  useEffect(() => {
    let request: AbortController | null = null;
    const selectedId = selected?.id;
    const changed = () => {
      setDeals([]);
      setNext(null);
      setRefresh((n) => n + 1);
      if (!selectedId) return;
      request?.abort();
      const current = new AbortController();
      request = current;
      void getActivity(locale, workspace, selectedId, null, current.signal)
        .then((result) => {
          if (current.signal.aborted) return;
          setActivity(result.data.results);
          setActivityNext(result.data.next);
        })
        .catch((error: unknown) => {
          if (!current.signal.aborted) handleError(error);
        });
    };
    window.addEventListener("deals-changed", changed);
    return () => {
      request?.abort();
      window.removeEventListener("deals-changed", changed);
    };
  }, [selected?.id, locale, workspace, handleError]);
  useEffect(() => {
    const epochRef = authorityEpoch;
    const requestsRef = mutationRequests;
    const authority = ++epochRef.current;
    return () => {
      if (epochRef.current === authority) ++epochRef.current;
      requestsRef.current.forEach((request) => request.abort());
      requestsRef.current.clear();
      setBusy(false);
    };
  }, [workspace, canWrite, canConfigure]);
  function refreshBoard() {
    setDeals([]);
    setNext(null);
    setRefresh((n) => n + 1);
  }
  const visibleStages = pipeline
    ? filter
      ? pipeline.stages.filter((s) => s.code === filter)
      : pipeline.stages.filter((s) => s.state === "active")
    : [];
  const missingStages = filter
    ? []
    : [...new Set(deals.map((deal) => deal.stage_code))]
        .filter(
          (code) => !pipeline?.stages.some((stage) => stage.code === code),
        )
        .map((code) => ({
          code,
          label_en: code,
          label_ar: code,
          kind: "open" as const,
          state: "active" as const,
          position: null,
        }));
  async function more(history = false) {
    const cursor = cursorFromLink(history ? activityNext : next);
    if (!cursor || (history && !selected)) return;
    const requestKey = `${history ? `activity:${selected?.id}` : "deals"}:${cursor}`;
    if (inFlightPages.current.has(requestKey)) return;
    inFlightPages.current.add(requestKey);
    const epoch = generation.current;
    const detailEpoch = detailGeneration.current;
    const controller = new AbortController();
    try {
      if (history && selected) {
        const result = await getActivity(
          locale,
          workspace,
          selected.id,
          cursor,
          controller.signal,
        );
        if (
          epoch === generation.current &&
          detailEpoch === detailGeneration.current
        ) {
          setActivity((a) => [...a, ...result.data.results]);
          setActivityNext(result.data.next);
        }
      } else {
        const result = await listDeals(
          locale,
          workspace,
          filter,
          cursor,
          controller.signal,
        );
        if (epoch === generation.current) {
          setDeals((d) => [...d, ...result.data.results]);
          setNext(result.data.next);
        }
      }
    } catch (e) {
      if (
        epoch === generation.current &&
        (!history || detailEpoch === detailGeneration.current)
      )
        handleError(e);
    } finally {
      inFlightPages.current.delete(requestKey);
    }
  }
  async function move() {
    if (!selected || !tag || busy) return;
    const authority = authorityEpoch.current;
    const detailEpoch = detailGeneration.current;
    const id = selected.id;
    const controller = new AbortController();
    mutationRequests.current.add(controller);
    setBusy(true);
    setError("");
    try {
      await moveDeal(
        locale,
        workspace,
        id,
        target,
        tag,
        keyFor(moveAttempt, JSON.stringify(["move", id, target, tag])),
        controller.signal,
      );
      if (authority !== authorityEpoch.current) return;
      moveAttempt.current = null;
      refreshBoard();
      if (detailEpoch === detailGeneration.current) await open(id);
    } catch (e) {
      if (
        authority === authorityEpoch.current &&
        (detailEpoch === detailGeneration.current || denied(e))
      )
        handleError(e);
    } finally {
      mutationRequests.current.delete(controller);
      if (authority === authorityEpoch.current) setBusy(false);
    }
  }
  function editStage(index: number, patch: Partial<StageDraft>) {
    setStages((items) =>
      items.map((s, i) => (i === index ? { ...s, ...patch } : s)),
    );
  }
  function reorder(index: number, delta: number) {
    setStages((items) => {
      const active = items.filter((s) => s.state === "active");
      const stage = items[index];
      const from = active.indexOf(stage);
      const to = from + delta;
      if (from < 0 || to < 0 || to >= active.length) return items;
      [active[from], active[to]] = [active[to], active[from]];
      return [...active, ...items.filter((s) => s.state === "archived")];
    });
  }
  async function save() {
    const expectedTag = editTag;
    if (!expectedTag || busy) return;
    const payload = stages.map((s) => ({
      code: s.code,
      label_en: s.label_en,
      label_ar: s.label_ar,
      state: s.state,
      position:
        s.state === "active"
          ? stages.filter((x) => x.state === "active").indexOf(s)
          : null,
    }));
    const authority = authorityEpoch.current;
    const controller = new AbortController();
    mutationRequests.current.add(controller);
    setBusy(true);
    setError("");
    try {
      await putPipeline(
        locale,
        workspace,
        payload,
        expectedTag,
        keyFor(
          pipelineAttempt,
          JSON.stringify(["pipeline", expectedTag, payload]),
        ),
        controller.signal,
      );
      if (authority !== authorityEpoch.current) return;
      pipelineAttempt.current = null;
      setNotice(c.saved);
      setPipelineTag(null);
      setEditing(false);
      setEditTag(null);
      setPipelineConflict(false);
      refreshBoard();
    } catch (e) {
      if (authority === authorityEpoch.current) {
        if (e instanceof DealError && e.code === "precondition_failed") {
          setPipelineConflict(true);
          setPipelineTag(null);
          setEditTag(null);
          setEditing(false);
        }
        handleError(e);
      }
    } finally {
      mutationRequests.current.delete(controller);
      if (authority === authorityEpoch.current) setBusy(false);
    }
  }
  const label = (code: string) => {
    const stage = pipeline?.stages.find((s) => s.code === code);
    return stage ? stageLabel(stage, locale) : code;
  };
  function toggleEditor() {
    if (editing) {
      setEditing(false);
      setEditTag(null);
      return;
    }
    setStages(
      pipeline?.stages
        .filter((s) => s.kind === "open")
        .map((s) => ({ ...s, persisted: true })) ?? [],
    );
    setEditTag(pipelineTag);
    setEditing(true);
  }
  return (
    <section
      className="workspace-leads workspace-deals"
      aria-labelledby="deals-heading"
    >
      <div className="workspace-leads-heading">
        <h2 id="deals-heading">{c.heading}</h2>
        <label>
          {c.stage}
          <select
            value={filter}
            onChange={(e) => {
              setDeals([]);
              setNext(null);
              setFilter(e.target.value);
            }}
          >
            <option value="">{c.all}</option>
            {pipeline?.stages.map((s) => (
              <option key={s.code} value={s.code}>
                {stageLabel(s, locale)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && (
        <div className="workspace-leads-alert" role="alert">
          {error}{" "}
          <button
            type="button"
            onClick={() => {
              setError("");
              if (pipelineConflict) {
                setPipelineConflict(false);
                setEditing(false);
                setEditTag(null);
              }
              refreshBoard();
              if (selected) void open(selected.id);
            }}
          >
            {c.reload}
          </button>
        </div>
      )}
      {notice && <p role="status">{notice}</p>}
      {pipeline && (
        <>
          <div className="workspace-deals-board">
            {[...visibleStages, ...missingStages].map((s) => (
              <section className="workspace-leads-detail" key={s.code}>
                <h3>{stageLabel(s, locale)}</h3>
                {deals
                  .filter((d) => d.stage_code === s.code)
                  .map((d) => (
                    <article className="workspace-deals-card" key={d.id}>
                      <strong>{d.title}</strong>
                      <time dateTime={d.updated_at}>
                        {new Date(d.updated_at).toLocaleDateString(locale)}
                      </time>
                      <button type="button" onClick={() => void open(d.id)}>
                        {c.open}
                      </button>
                    </article>
                  ))}
              </section>
            ))}
          </div>
          {deals.length === 0 && <p>{c.empty}</p>}
          {next && (
            <button type="button" onClick={() => void more()}>
              {c.next}
            </button>
          )}
        </>
      )}
      {selected && (
        <section className="workspace-leads-detail">
          <div className="workspace-leads-detail-heading">
            <h3>{selected.title}</h3>
            <button
              type="button"
              onClick={() => {
                ++detailGeneration.current;
                detailRequest.current?.abort();
                detailRequest.current = null;
                setSelected(null);
              }}
            >
              {c.close}
            </button>
          </div>
          <p>
            {c.stage}: {label(selected.stage_code)}
          </p>
          <DealFollowUps
            locale={locale}
            workspace={workspace}
            timeZone={timeZone}
            canManage={canWrite}
            dealId={selected.id}
            actorMembershipId={actorMembershipId}
          />
          <button
            type="button"
            onClick={() =>
              window.dispatchEvent(
                new CustomEvent("open-workspace-lead", {
                  detail: selected.lead_id,
                }),
              )
            }
          >
            {c.lead}
          </button>
          {canWrite && tag && (
            <div>
              <label>
                {c.move}
                <select
                  value={target}
                  onChange={(e) => setTarget(e.target.value)}
                >
                  {pipeline?.stages
                    .filter((s) => s.state === "active")
                    .map((s) => (
                      <option key={s.code} value={s.code}>
                        {stageLabel(s, locale)}
                      </option>
                    ))}
                </select>
              </label>
              <button type="button" disabled={busy} onClick={() => void move()}>
                {c.move}
              </button>
            </div>
          )}
          <h4>{c.history}</h4>
          <ol>
            {activity.map((a) => (
              <li key={a.id}>
                {a.kind === "created"
                  ? c.created
                  : a.kind === "stage_changed"
                    ? c.moved
                    : {
                        follow_up_created: c.followUpCreated,
                        follow_up_updated: c.followUpUpdated,
                        follow_up_completed: c.followUpCompleted,
                        follow_up_cancelled: c.followUpCancelled,
                      }[a.kind]}
                {(a.kind === "created" || a.kind === "stage_changed") && (
                  <>
                    : {a.from_stage_code && <>{label(a.from_stage_code)} → </>}
                    {label(a.to_stage_code)}
                  </>
                )}{" "}
                <time dateTime={a.occurred_at}>
                  {new Date(a.occurred_at).toLocaleString(locale)}
                </time>
              </li>
            ))}
          </ol>
          {activityNext && (
            <button type="button" onClick={() => void more(true)}>
              {c.next}
            </button>
          )}
        </section>
      )}
      {canConfigure && pipeline && (
        <section className="workspace-leads-form">
          <button
            type="button"
            disabled={!pipelineTag || busy}
            onClick={toggleEditor}
          >
            {c.configure}
          </button>
          {editing && (
            <>
              <div>
                {stages.map((s, i) => (
                  <fieldset key={i} className="workspace-leads-form-grid">
                    <label>
                      {c.code}
                      <input
                        value={s.code}
                        disabled={busy || s.persisted}
                        onChange={(e) => editStage(i, { code: e.target.value })}
                      />
                    </label>
                    <label>
                      {c.english}
                      <input
                        maxLength={80}
                        disabled={busy || s.state === "archived"}
                        value={s.label_en}
                        onChange={(e) =>
                          editStage(i, { label_en: e.target.value })
                        }
                      />
                    </label>
                    <label>
                      {c.arabic}
                      <input
                        maxLength={80}
                        disabled={busy || s.state === "archived"}
                        value={s.label_ar}
                        onChange={(e) =>
                          editStage(i, { label_ar: e.target.value })
                        }
                      />
                    </label>
                    <div>
                      <button
                        type="button"
                        onClick={() => reorder(i, -1)}
                        disabled={busy || s.state === "archived"}
                      >
                        {c.up}
                      </button>
                      <button
                        type="button"
                        onClick={() => reorder(i, 1)}
                        disabled={busy || s.state === "archived"}
                      >
                        {c.down}
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          editStage(i, {
                            state: s.state === "active" ? "archived" : "active",
                          })
                        }
                      >
                        {s.state === "active" ? c.archive : c.restore}
                      </button>
                    </div>
                  </fieldset>
                ))}
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  setStages((s) => [
                    ...s,
                    {
                      code: "",
                      label_en: "",
                      label_ar: "",
                      kind: "open",
                      state: "active",
                      position: null,
                      persisted: false,
                    },
                  ])
                }
              >
                {c.add}
              </button>
              <button type="button" disabled={busy} onClick={() => void save()}>
                {c.save}
              </button>
            </>
          )}
        </section>
      )}
    </section>
  );
}
