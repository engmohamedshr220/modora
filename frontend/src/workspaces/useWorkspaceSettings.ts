import { useCallback, useEffect, useRef, useState } from "react";
import type { Locale } from "../i18n/messages";
import {
  currentWorkspace,
  updateWorkspace,
  WorkspaceError,
  type SettingsPatch,
  type SettingsSnapshot,
} from "./api";

export const settingFields = [
  "default_locale",
  "currency",
  "time_zone",
] as const;
export type SettingField = (typeof settingFields)[number];
export const settingChoices: Record<SettingField, readonly string[]> = {
  default_locale: ["ar", "en"],
  currency: ["EGP", "SAR", "AED", "USD"],
  time_zone: ["Africa/Cairo", "Asia/Riyadh", "Asia/Dubai", "Etc/UTC"],
};

export type Draft = Record<SettingField, string>;
type EditorState = {
  base: SettingsSnapshot | null;
  draft: Draft | null;
  mode: "summary" | "edit" | "review" | "check";
  reason?: "stale" | "unknown" | "unavailable";
  submitted?: SettingsPatch;
  notice?: "saved" | "failure" | "cooldown" | "review" | "checking";
  errors: string[];
  busy: boolean;
  deadline: number;
  focus: number;
  target?: SettingField | "heading" | "edit";
};
const empty: EditorState = {
  base: null,
  draft: null,
  mode: "summary",
  errors: [],
  busy: false,
  deadline: 0,
  focus: 0,
};

export function defaults(snapshot: SettingsSnapshot): Draft {
  const { default_locale, currency, time_zone } = snapshot.workspace;
  return { default_locale, currency, time_zone };
}

export function difference(
  base: SettingsSnapshot,
  draft: Draft,
): SettingsPatch {
  return Object.fromEntries(
    settingFields
      .filter((field) => draft[field] !== base.workspace[field])
      .map((field) => [field, draft[field]]),
  );
}

export function useWorkspaceSettings(
  onSnapshot: (snapshot: SettingsSnapshot) => void,
) {
  const [state, setState] = useState<EditorState>(empty);
  const latest = useRef(state);
  const request = useRef<AbortController | null>(null);
  const sequence = useRef(0);
  const put = useCallback((next: EditorState) => {
    latest.current = next;
    setState(next);
  }, []);
  const conceal = useCallback(() => {
    sequence.current += 1;
    request.current?.abort();
    const current = latest.current;
    if (current.busy && current.submitted) {
      put({
        ...current,
        busy: false,
        mode: "check",
        reason: "unknown",
        notice: "checking",
      });
    }
  }, [put]);
  const reset = useCallback(() => {
    sequence.current += 1;
    request.current?.abort();
    put(empty);
  }, [put]);
  const accept = useCallback(
    (snapshot: SettingsSnapshot) => {
      const current = latest.current;
      if (
        !current.base ||
        current.base.workspace.id !== snapshot.workspace.id
      ) {
        put({ ...empty, base: snapshot });
        return;
      }
      if (current.mode === "check") {
        const submitted = current.submitted ?? {};
        const matches = Object.entries(submitted).every(
          ([field, value]) =>
            snapshot.workspace[field as SettingField] === value,
        );
        if (current.reason === "unknown" && matches) {
          put({
            ...empty,
            base: snapshot,
            notice: "saved",
            focus: current.focus + 1,
            target: "heading",
          });
        } else if (
          current.reason === "unavailable" &&
          current.base.etag === snapshot.etag
        ) {
          put({
            ...current,
            base: snapshot,
            mode: "edit",
            busy: false,
            notice: current.deadline > Date.now() ? "cooldown" : "failure",
            submitted: undefined,
          });
        } else {
          put({
            ...current,
            base: snapshot,
            mode: "review",
            busy: false,
            notice: "review",
            submitted,
          });
        }
      } else if (
        current.mode === "edit" &&
        current.draft &&
        current.base.etag !== snapshot.etag
      ) {
        put({
          ...current,
          base: snapshot,
          mode: "review",
          notice: "review",
          submitted: difference(current.base, current.draft),
          busy: false,
        });
      } else {
        put({ ...current, base: snapshot, busy: false });
      }
    },
    [put],
  );

  useEffect(() => {
    if (!state.deadline) return;
    const timer = window.setTimeout(
      () => {
        const current = latest.current;
        put({
          ...current,
          deadline: 0,
          notice: current.notice === "cooldown" ? undefined : current.notice,
        });
      },
      Math.max(0, state.deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [state.deadline, put]);

  function edit() {
    const current = latest.current;
    if (!current.base) return;
    put({
      ...current,
      mode: "edit",
      draft: defaults(current.base),
      errors: [],
      notice: undefined,
      focus: current.focus + 1,
      target: "default_locale",
    });
  }
  function cancel() {
    const current = latest.current;
    put({
      ...current,
      mode: "summary",
      draft: null,
      submitted: undefined,
      errors: [],
      notice: undefined,
      focus: current.focus + 1,
      target: "edit",
    });
  }
  function change(field: SettingField, value: string) {
    const current = latest.current;
    if (!current.draft) return;
    put({
      ...current,
      draft: { ...current.draft, [field]: value },
      errors: current.errors.filter((error) => error !== field),
      notice: undefined,
    });
  }
  function apply() {
    const current = latest.current;
    if (!current.base) return;
    put({
      ...current,
      mode: "edit",
      draft: { ...defaults(current.base), ...current.submitted },
      submitted: undefined,
      notice: undefined,
      errors: [],
      focus: current.focus + 1,
      target: "default_locale",
    });
  }
  async function check(locale: Locale) {
    const current = latest.current;
    if (!current.base || current.busy) return;
    const controller = new AbortController();
    request.current = controller;
    const started = ++sequence.current;
    put({ ...current, busy: true, notice: "checking" });
    try {
      const snapshot = await currentWorkspace(
        locale,
        current.base.workspace.id,
        controller.signal,
      );
      if (started !== sequence.current) return;
      accept(snapshot);
      onSnapshot(snapshot);
    } catch (error) {
      if (started !== sequence.current) return;
      if (
        error instanceof WorkspaceError &&
        ["authentication_required", "not_found", "permission_denied"].includes(
          error.code,
        )
      ) {
        reset();
        window.dispatchEvent(new Event("workspace-authority-lost"));
      } else {
        put({
          ...latest.current,
          mode: "check",
          busy: false,
          notice: "checking",
        });
      }
    }
  }
  async function save(locale: Locale) {
    const current = latest.current;
    if (
      !current.base ||
      !current.draft ||
      current.mode !== "edit" ||
      current.busy ||
      current.deadline
    )
      return;
    const patch = difference(current.base, current.draft);
    if (!Object.keys(patch).length) return;
    const controller = new AbortController();
    request.current = controller;
    const started = ++sequence.current;
    put({
      ...current,
      busy: true,
      submitted: patch,
      errors: [],
      notice: undefined,
    });
    try {
      const snapshot = await updateWorkspace(
        locale,
        current.base,
        patch,
        controller.signal,
      );
      if (started !== sequence.current) return;
      put({
        ...empty,
        base: snapshot,
        notice: "saved",
        focus: current.focus + 1,
        target: "heading",
      });
      onSnapshot(snapshot);
    } catch (error) {
      if (started !== sequence.current) return;
      const code =
        error instanceof WorkspaceError ? error.code : "transport_error";
      if (
        ["authentication_required", "not_found", "permission_denied"].includes(
          code,
        )
      ) {
        reset();
        window.dispatchEvent(new Event("workspace-authority-lost"));
      } else if (code === "validation_error") {
        const fields = error instanceof WorkspaceError ? error.fields : [];
        const affected = settingFields.filter((field) =>
          fields.includes(field),
        );
        put({
          ...latest.current,
          busy: false,
          errors: affected,
          notice: affected.length ? undefined : "failure",
          focus: current.focus + 1,
          target: affected[0],
        });
      } else if (code === "rate_limited") {
        const retry = error instanceof WorkspaceError ? error.retryAfter : 0;
        put({
          ...latest.current,
          busy: false,
          deadline: Date.now() + Math.max(1, retry) * 1000,
          notice: "cooldown",
        });
      } else {
        const reason =
          code === "precondition_failed"
            ? "stale"
            : code === "service_unavailable"
              ? "unavailable"
              : "unknown";
        put({
          ...latest.current,
          busy: false,
          mode: "check",
          reason,
          deadline:
            reason === "unavailable" &&
            error instanceof WorkspaceError &&
            error.retryAfter > 0
              ? Date.now() + error.retryAfter * 1000
              : latest.current.deadline,
          notice: "checking",
        });
        await check(locale);
      }
    }
  }
  return {
    state,
    conceal,
    reset,
    accept,
    edit,
    cancel,
    change,
    apply,
    check,
    save,
  };
}
