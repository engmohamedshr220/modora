import { useEffect, useRef, useState } from "react";
import { scheduleMessages, type Locale } from "../i18n/messages";
import type { LocalizedText } from "./catalogApi";
import { listScheduleProviders, scheduleFailureFor } from "./scheduleApi";
import {
  WeeklyScheduleEditor,
  WorkspaceScheduleRules,
} from "./WorkspaceScheduleRules";

type Props = { locale: Locale; workspace: string };

function label(text: LocalizedText, locale: Locale) {
  return text[locale] || text.en || text.ar;
}

function ScheduleChoices({ locale, workspace }: Props) {
  const copy = scheduleMessages[locale];
  const [choices, setChoices] = useState<Awaited<
    ReturnType<typeof listScheduleProviders>
  > | null>(null);
  const providers = choices?.providers ?? [];
  const [failure, setFailure] = useState<ReturnType<
    typeof scheduleFailureFor
  > | null>(null);
  const [providerId, setProviderId] = useState("");
  const [locationId, setLocationId] = useState("");
  const [revision, setRevision] = useState(0);
  const currentLocale = useRef(locale);
  useEffect(() => {
    currentLocale.current = locale;
  }, [locale]);
  useEffect(() => {
    const controller = new AbortController();
    void listScheduleProviders(
      currentLocale.current,
      workspace,
      controller.signal,
    )
      .then((rows) => {
        if (!controller.signal.aborted) setChoices(rows);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setFailure(scheduleFailureFor(error));
      });
    return () => controller.abort();
  }, [workspace, revision]);

  const provider = providers.find((item) => item.id === providerId);
  const locations = provider?.locations ?? choices?.locations ?? [];
  const location = locations.find((item) => item.id === locationId);
  return (
    <>
      {!choices && !failure && <p role="status">{copy.loading}</p>}
      {failure && <p role="alert">{copy[failure]}</p>}
      {choices && providers.length === 0 && <p role="status">{copy.empty}</p>}
      {choices && choices.locations.length > 0 && (
        <div className="schedule-selectors">
          <label>
            {copy.provider}
            <select
              value={providerId}
              onChange={(event) => {
                setProviderId(event.target.value);
                const selected = providers.find(
                  (item) => item.id === event.target.value,
                );
                if (
                  selected &&
                  !selected.locations.some((item) => item.id === locationId)
                ) {
                  setLocationId("");
                }
              }}
            >
              <option value="">{copy.selectProvider}</option>
              {providers.map((item) => (
                <option key={item.id} value={item.id}>
                  {label(item.display_name, locale)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {copy.location}
            <select
              value={locationId}
              disabled={locations.length === 0}
              onChange={(event) => setLocationId(event.target.value)}
            >
              <option value="">{copy.selectLocation}</option>
              {locations.map((item) => (
                <option key={item.id} value={item.id}>
                  {label(item.name, locale)}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {(choices || failure) && (
        <button
          type="button"
          onClick={() => {
            setChoices(null);
            setFailure(null);
            setProviderId("");
            setLocationId("");
            setRevision((value) => value + 1);
          }}
        >
          {copy.refreshChoices}
        </button>
      )}
      {provider && location && (
        <WeeklyScheduleEditor
          key={provider.id + "/" + location.id}
          provider={provider.id}
          location={location.id}
          locale={locale}
          workspace={workspace}
        />
      )}
      {location && (
        <WorkspaceScheduleRules
          key={location.id + "/" + (provider?.id ?? "")}
          locale={locale}
          workspace={workspace}
          location={location.id}
          provider={provider?.id ?? null}
        />
      )}
    </>
  );
}

export function WorkspaceSchedule({ locale, workspace }: Props) {
  const [opened, setOpened] = useState(false);
  return (
    <section className="workspace-schedule">
      <details
        onToggle={(event) => {
          if (event.currentTarget.open) setOpened(true);
        }}
      >
        <summary>{scheduleMessages[locale].heading}</summary>
        {opened && <ScheduleChoices locale={locale} workspace={workspace} />}
      </details>
    </section>
  );
}
