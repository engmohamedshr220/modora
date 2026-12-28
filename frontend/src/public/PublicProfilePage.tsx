import { useEffect, useState } from "react";
import { publicProfileMessages, type Locale } from "../i18n/messages";
import {
  fetchPublicProfile,
  type LocalizedText,
  type ProfileOffering,
} from "../workspaces/catalogApi";
import { PublicAppointmentBooking } from "./PublicAppointmentBooking";
import { PublicMenuOrder } from "./PublicMenuOrder";

function localizedText(value: LocalizedText, locale: Locale): string {
  const primary = value[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? value.en : value.ar)?.trim();
  return fallback || "";
}

export function PublicProfilePage({
  locale,
  slug,
}: {
  locale: Locale;
  slug: string;
}) {
  const copy = publicProfileMessages[locale];
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [offering, setOffering] = useState<ProfileOffering | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    void fetchPublicProfile(locale, slug, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setOffering(result);
        setLoadError(false);
        setLoading(false);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setLoadError(true);
        setLoading(false);
      });
    return () => controller.abort();
  }, [locale, slug, tick]);

  function retry() {
    setLoading(true);
    setLoadError(false);
    setTick((value) => value + 1);
  }

  if (loading) {
    return (
      <section className="public-profile">
        <p role="status">{copy.loading}</p>
      </section>
    );
  }

  if (loadError) {
    return (
      <section className="public-profile">
        <div className="profile-banner" role="alert">
          <p>{copy.loadFailed}</p>
          <div className="registration-actions">
            <button type="button" onClick={retry}>
              {copy.retry}
            </button>
          </div>
        </div>
      </section>
    );
  }

  if (!offering) {
    return (
      <section className="public-profile">
        <h1>{copy.notFoundHeading}</h1>
        <p>{copy.notFoundBody}</p>
        <p>
          <a href="/">{copy.backHome}</a>
        </p>
      </section>
    );
  }

  const { profile, locations, services, providers } = offering;
  const headline = localizedText(profile.headline, locale);
  const bio = localizedText(profile.bio, locale);

  return (
    <article className="public-profile">
      <header>
        <h1>
          <bdi>{localizedText(profile.display_name, locale)}</bdi>
        </h1>
        {headline && (
          <p>
            <strong>
              <bdi>{headline}</bdi>
            </strong>
          </p>
        )}
        {bio && (
          <p>
            <bdi>{bio}</bdi>
          </p>
        )}
      </header>

      <PublicAppointmentBooking
        locale={locale}
        slug={slug}
        profile={offering}
      />

      <PublicMenuOrder locale={locale} slug={slug} />

      <section aria-labelledby="public-locations-heading">
        <h2 id="public-locations-heading">{copy.locationsHeading}</h2>
        {locations.length === 0 ? (
          <p>{copy.noLocations}</p>
        ) : (
          <ul className="location-list">
            {locations.map((loc) => {
              const addr = loc.address
                ? localizedText(loc.address, locale)
                : "";
              const meeting = loc.meeting_instructions
                ? localizedText(loc.meeting_instructions, locale)
                : "";
              return (
                <li key={loc.id} className="location-card">
                  <div className="location-card-header">
                    <strong>
                      <bdi>{localizedText(loc.name, locale)}</bdi>
                    </strong>
                    <span className="location-badge">
                      {loc.kind === "physical" ? copy.physical : copy.virtual}
                    </span>
                  </div>
                  <p className="profile-hint">
                    <bdi dir="ltr">{loc.time_zone}</bdi>
                  </p>
                  {addr && (
                    <p>
                      <bdi>{addr}</bdi>
                    </p>
                  )}
                  {meeting && (
                    <p>
                      <bdi>{meeting}</bdi>
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-labelledby="public-services-heading">
        <h2 id="public-services-heading">{copy.servicesHeading}</h2>
        {services.length === 0 ? (
          <p>{copy.noServices}</p>
        ) : (
          <ul className="location-list">
            {services.map((svc) => {
              const desc = localizedText(svc.description, locale);
              return (
                <li key={svc.id} className="location-card">
                  <div className="location-card-header">
                    <strong>
                      <bdi>{localizedText(svc.name, locale)}</bdi>
                    </strong>
                    <span className="location-badge">
                      {svc.duration_minutes} {copy.minutesUnit}
                    </span>
                  </div>
                  <p className="profile-hint">
                    <bdi>
                      {svc.price_amount !== null
                        ? `${svc.price_amount} ${svc.currency}`
                        : copy.freeOrTbd}
                    </bdi>
                  </p>
                  {desc && (
                    <p>
                      <bdi>{desc}</bdi>
                    </p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      <section aria-labelledby="public-providers-heading">
        <h2 id="public-providers-heading">{copy.providersHeading}</h2>
        {providers.length === 0 ? (
          <p>{copy.noProviders}</p>
        ) : (
          <ul className="location-list">
            {providers.map((prov) => (
              <li key={prov.id} className="location-card">
                <strong>
                  <bdi>{localizedText(prov.display_name, locale)}</bdi>
                </strong>
              </li>
            ))}
          </ul>
        )}
      </section>
    </article>
  );
}
