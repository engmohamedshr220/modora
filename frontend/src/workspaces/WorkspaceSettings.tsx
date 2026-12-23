import { useEffect, useRef, type FormEvent } from "react";
import { settingsMessages, type Locale } from "../i18n/messages";
import {
  defaults,
  difference,
  settingChoices,
  settingFields,
  type SettingField,
  type useWorkspaceSettings,
} from "./useWorkspaceSettings";

export function WorkspaceSettings({
  locale,
  editor,
}: {
  locale: Locale;
  editor: ReturnType<typeof useWorkspaceSettings>;
}) {
  const copy = settingsMessages[locale];
  const { state } = editor;
  const heading = useRef<HTMLHeadingElement>(null);
  const editButton = useRef<HTMLButtonElement>(null);
  const inputs = useRef<
    Partial<Record<SettingField, HTMLSelectElement | null>>
  >({});
  useEffect(() => {
    if (!state.focus) return;
    if (state.target === "heading") heading.current?.focus();
    else if (state.target === "edit") editButton.current?.focus();
    else if (state.target) inputs.current[state.target]?.focus();
  }, [state.focus, state.target]);
  if (!state.base) return null;
  const values = defaults(state.base);
  const dirty =
    state.draft && Object.keys(difference(state.base, state.draft)).length > 0;
  function submit(event: FormEvent) {
    event.preventDefault();
    void editor.save(locale);
  }
  return (
    <section aria-labelledby="settings-heading">
      <h2 id="settings-heading" ref={heading} tabIndex={-1}>
        {copy.heading}
      </h2>
      {state.notice && <p role="status">{copy[state.notice]}</p>}
      {state.mode === "summary" && (
        <>
          <dl>
            {settingFields.map((field) => (
              <div key={field}>
                <dt>{copy[field]}</dt>
                <dd>
                  <bdi>{copy.options[values[field]] ?? values[field]}</bdi>
                </dd>
              </div>
            ))}
          </dl>
          <button type="button" ref={editButton} onClick={editor.edit}>
            {copy.edit}
          </button>
        </>
      )}
      {state.mode === "edit" && state.draft && (
        <form onSubmit={submit}>
          {settingFields.map((field) => (
            <div key={field}>
              <label htmlFor={"setting-" + field}>{copy[field]}</label>
              <select
                id={"setting-" + field}
                ref={(element) => {
                  inputs.current[field] = element;
                }}
                value={state.draft?.[field]}
                disabled={state.busy}
                aria-invalid={state.errors.includes(field)}
                aria-describedby={
                  state.errors.includes(field) ? "error-" + field : undefined
                }
                onChange={(event) => editor.change(field, event.target.value)}
              >
                {!settingChoices[field].includes(values[field]) && (
                  <option value={values[field]}>{values[field]}</option>
                )}
                {settingChoices[field].map((value) => (
                  <option key={value} value={value}>
                    {copy.options[value] ?? value}
                  </option>
                ))}
              </select>
              {state.errors.includes(field) && (
                <p id={"error-" + field}>{copy.invalid}</p>
              )}
            </div>
          ))}
          <button
            type="submit"
            disabled={!dirty || state.busy || !!state.deadline}
          >
            {copy.save}
          </button>
          <button type="button" disabled={state.busy} onClick={editor.cancel}>
            {copy.cancel}
          </button>
        </form>
      )}
      {state.mode === "review" && (
        <>
          <h3>{copy.latest}</h3>
          <dl>
            {settingFields.map((field) => (
              <div key={field}>
                <dt>{copy[field]}</dt>
                <dd>
                  <bdi>{copy.options[values[field]] ?? values[field]}</bdi>
                </dd>
              </div>
            ))}
          </dl>
          <h3>{copy.intended}</h3>
          <dl>
            {settingFields
              .filter((field) => state.submitted?.[field] !== undefined)
              .map((field) => (
                <div key={field}>
                  <dt>{copy[field]}</dt>
                  <dd>
                    <bdi>
                      {copy.options[state.submitted?.[field] ?? ""] ??
                        state.submitted?.[field]}
                    </bdi>
                  </dd>
                </div>
              ))}
          </dl>
          <button type="button" onClick={editor.apply}>
            {copy.apply}
          </button>
          <button type="button" onClick={editor.cancel}>
            {copy.cancel}
          </button>
        </>
      )}
      {state.mode === "check" && !state.busy && (
        <button type="button" onClick={() => void editor.check(locale)}>
          {copy.check}
        </button>
      )}
    </section>
  );
}
