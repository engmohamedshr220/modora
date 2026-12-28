import { useEffect, useState, type FormEvent } from "react";
import type { Locale } from "../i18n/messages";
import { OFFERING_TO_APP_KEY } from "../workspaces/workspaceApps";
import {
  fetchPublicOfferings,
  submitWaitlist,
  WaitlistApiError,
  type PublicOffering,
} from "./waitlistApi";

const copyByLocale = {
  en: {
    eyebrow: "Modular Business Platform",
    heroTitle: "Run your business operations with clarity and confidence",
    heroBody:
      "Modora brings together appointments, multi-branch teams, bookable resources, capacity sessions, CRM, billing & payments, menus & orders, and legal case management in one bilingual platform.",
    ctaRegister: "Create an account",
    ctaSignIn: "Sign in",
    ctaWorkspace: "Open workspace",
    availableHeading: "Available now",
    availableSubtitle:
      "Every module is ready to use inside your workspace and backed by a versioned Developer API.",
    availableBadge: "Available",
    openAppLabel: "Open app",
    comingSoonHeading: "Coming soon",
    comingSoonBadge: "Coming Soon",
    comingSoonIntro:
      "Planned capabilities are labeled Coming Soon until their release checks pass. Join the optional waitlist for updates.",
    waitlistHeading: "Join the waitlist",
    emailLabel: "Email address",
    emailPlaceholder: "you@example.com",
    offeringLabel: "Offering you are interested in",
    consentLabel:
      "I agree to receive occasional updates when this offering becomes available.",
    privacyNotice:
      "Privacy notice: We store only your email, preferred language, selected offering, and consent timestamp. You can opt out anytime.",
    submitLabel: "Join waitlist",
    submittingLabel: "Submitting...",
    consentError: "Please check the consent box to join the waitlist.",
    emailError: "Please enter a valid email address.",
    successCreated:
      "You are on the waitlist. We will notify you when it launches.",
    successDuplicate: "You are already on the waitlist for this offering.",
    genericError: "Could not submit your request. Please try again.",
    rateLimitedError: "Too many requests. Please wait a moment and try again.",
    loadError: "Could not load offerings right now.",
  },
  ar: {
    eyebrow: "منصة الأعمال المعيارية",
    heroTitle: "أدر عمليات عملك بوضوح وثقة",
    heroBody:
      "تجمع مودورا بين جدولة المواعيد وإدارة الفرق والفروع والموارد الحصرية والجلسات الجماعية وإدارة المبيعات والفوترة والمدفوعات والقوائم والطلبات وإدارة القضايا القانونية في منصة واحدة ثنائية اللغة.",
    ctaRegister: "إنشاء حساب",
    ctaSignIn: "تسجيل الدخول",
    ctaWorkspace: "فتح مساحة العمل",
    availableHeading: "متاح الآن",
    availableSubtitle:
      "جميع الوحدات جاهزة للاستخدام داخل مساحة عملك ومدعومة بواجهة برمجية موثقة للمطورين.",
    availableBadge: "متاح",
    openAppLabel: "فتح التطبيق",
    comingSoonHeading: "قريباً",
    comingSoonBadge: "قريباً",
    comingSoonIntro:
      "تبقى القدرات المخططة بوسم قريباً حتى تجتاز فحوصات الإطلاق. يمكنك الانضمام اختيارياً إلى قائمة الانتظار.",
    waitlistHeading: "انضم إلى قائمة الانتظار",
    emailLabel: "البريد الإلكتروني",
    emailPlaceholder: "you@example.com",
    offeringLabel: "الخدمة التي تهمك",
    consentLabel: "أوافق على تلقي تحديثات عند توفر هذه الخدمة.",
    privacyNotice:
      "إشعار الخصوصية: نحفظ فقط بريدك الإلكتروني واللغة المفضلة والخدمة المختارة ووقت الموافقة.",
    submitLabel: "انضم للقائمة",
    submittingLabel: "جارٍ الإرسال...",
    consentError: "يرجى تحديد مربع الموافقة للانضمام إلى قائمة الانتظار.",
    emailError: "يرجى إدخال بريد إلكتروني صحيح.",
    successCreated: "تم تسجيلك في قائمة الانتظار. سنخبرك عند الإطلاق.",
    successDuplicate: "أنت مسجل بالفعل في قائمة الانتظار لهذه الخدمة.",
    genericError: "تعذر إرسال طلبك. يرجى المحاولة مرة أخرى.",
    rateLimitedError: "محاولات كثيرة جداً. يرجى الانتظار قليلاً ثم المحاولة.",
    loadError: "تعذر تحميل قائمة الخدمات حالياً.",
  },
} as const;

function OfferingIcon({ slug }: { slug: string }) {
  switch (slug) {
    case "solo_appointments":
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect
            x="3"
            y="5"
            width="18"
            height="16"
            rx="2.5"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <path
            d="M8 3v4M16 3v4M3 10h18M9 15l2 2 4-4"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "team_scheduling":
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <circle cx="9" cy="8" r="3" stroke="currentColor" strokeWidth="1.8" />
          <path
            d="M3.5 19c.7-3 2.7-4.8 5.5-4.8s4.8 1.8 5.5 4.8"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
          <circle
            cx="17"
            cy="9"
            r="2.4"
            stroke="currentColor"
            strokeWidth="1.7"
          />
          <path
            d="M16 14.5c2 .4 3.6 1.8 4.2 4.5"
            stroke="currentColor"
            strokeWidth="1.7"
            strokeLinecap="round"
          />
        </svg>
      );
    case "resources":
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M5 20V5.5A1.5 1.5 0 016.5 4h11A1.5 1.5 0 0119 5.5V20M3 20h18M9.5 8.5h5M9.5 13h5"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      );
    case "capacity":
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect
            x="3.5"
            y="5"
            width="17"
            height="14"
            rx="2.5"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <path
            d="M7.5 14h9M7.5 10h6"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      );
    case "crm":
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M4 5.5h16l-6.2 7.2v5.3L10.2 19.5v-6.8L4 5.5z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "payments":
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect
            x="3"
            y="5.5"
            width="18"
            height="13"
            rx="2.5"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <path
            d="M3 10h18M7 14.5h4"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      );
    case "orders":
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M5 7h14l-1.2 12.5H6.2L5 7z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
          <path
            d="M9 7a3 3 0 016 0"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      );
    case "legal":
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <path
            d="M6 3.5h8.5L19 8v12a1 1 0 01-1 1H6a1 1 0 01-1-1V4.5a1 1 0 011-1z"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinejoin="round"
          />
          <path
            d="M9 12.5h6M9 16h4"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect
            x="4"
            y="4"
            width="7"
            height="7"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <rect
            x="13"
            y="4"
            width="7"
            height="7"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <rect
            x="4"
            y="13"
            width="7"
            height="7"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.8"
          />
          <rect
            x="13"
            y="13"
            width="7"
            height="7"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.8"
          />
        </svg>
      );
  }
}

export function LandingPage({ locale }: { locale: Locale }) {
  const copy = copyByLocale[locale];
  const [offerings, setOfferings] = useState<PublicOffering[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);

  const [email, setEmail] = useState("");
  const [offeringSlug, setOfferingSlug] = useState("team_scheduling");
  const [consent, setConsent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchPublicOfferings(controller.signal)
      .then((items) => {
        setLoadFailed(false);
        setOfferings(items);
        const firstComingSoon = items.find((item) => item.waitlist_enabled);
        if (firstComingSoon) {
          setOfferingSlug((current) =>
            items.some((item) => item.slug === current && item.waitlist_enabled)
              ? current
              : firstComingSoon.slug,
          );
        }
      })
      .catch((err: unknown) => {
        if ((err as { name?: string })?.name !== "AbortError") {
          setLoadFailed(true);
        }
      });
    return () => controller.abort();
  }, []);

  const availableOfferings = offerings.filter(
    (item) => item.status === "available",
  );
  const comingSoonOfferings = offerings.filter((item) => item.waitlist_enabled);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorMessage(null);
    setSuccessMessage(null);

    const trimmedEmail = email.trim();
    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setErrorMessage(copy.emailError);
      return;
    }
    if (!consent) {
      setErrorMessage(copy.consentError);
      return;
    }

    setSubmitting(true);
    try {
      const result = await submitWaitlist({
        email: trimmedEmail,
        locale,
        offering_slug: offeringSlug,
        consent: true,
      });
      setSuccessMessage(
        result.already_registered ? copy.successDuplicate : copy.successCreated,
      );
      setEmail("");
      setConsent(false);
    } catch (err: unknown) {
      if (err instanceof WaitlistApiError && err.status === 429) {
        setErrorMessage(copy.rateLimitedError);
      } else if (
        err instanceof WaitlistApiError &&
        err.code === "consent_required"
      ) {
        setErrorMessage(copy.consentError);
      } else if (
        err instanceof WaitlistApiError &&
        err.code === "invalid_email"
      ) {
        setErrorMessage(copy.emailError);
      } else {
        setErrorMessage(copy.genericError);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="landing-page">
      <section aria-labelledby="landing-hero-title" className="landing-hero">
        <span className="landing-eyebrow">{copy.eyebrow}</span>
        <h1 id="landing-hero-title">{copy.heroTitle}</h1>
        <p className="landing-hero-body">{copy.heroBody}</p>
        <div className="landing-hero-actions">
          <a href="/register" className="modora-btn modora-btn-primary">
            {copy.ctaRegister}
          </a>
          <a href="/sign-in" className="modora-btn modora-btn-secondary">
            {copy.ctaSignIn}
          </a>
          <a href="/account/workspace" className="modora-btn modora-btn-ghost">
            {copy.ctaWorkspace}
          </a>
        </div>
      </section>

      {loadFailed ? (
        <p role="alert" className="landing-error">
          {copy.loadError}
        </p>
      ) : null}

      <section aria-labelledby="available-heading" className="landing-section">
        <div className="landing-section-header">
          <h2 id="available-heading">{copy.availableHeading}</h2>
          <p>{copy.availableSubtitle}</p>
        </div>
        <div className="landing-apps-grid">
          {availableOfferings.map((item) => {
            const appKey = OFFERING_TO_APP_KEY[item.slug] ?? "all";
            const href =
              appKey === "all"
                ? "/account/workspace"
                : `/account/workspace?app=${encodeURIComponent(appKey)}`;
            return (
              <article key={item.slug} className="landing-app-card">
                <div className="landing-app-card-top">
                  <span className="landing-app-icon">
                    <OfferingIcon slug={item.slug} />
                  </span>
                  <span className="landing-badge-available">
                    {copy.availableBadge}
                  </span>
                </div>
                <h3>{locale === "ar" ? item.name_ar : item.name_en}</h3>
                <p>
                  {locale === "ar" ? item.description_ar : item.description_en}
                </p>
                <a href={href} className="landing-app-link">
                  <span>{copy.openAppLabel}</span>
                  <span aria-hidden="true">{locale === "ar" ? "←" : "→"}</span>
                </a>
              </article>
            );
          })}
        </div>
      </section>

      {comingSoonOfferings.length > 0 ? (
        <>
          <section
            aria-labelledby="coming-soon-heading"
            className="landing-section"
          >
            <div className="landing-section-header">
              <h2 id="coming-soon-heading">{copy.comingSoonHeading}</h2>
              <p>{copy.comingSoonIntro}</p>
            </div>
            <div className="landing-apps-grid">
              {comingSoonOfferings.map((item) => (
                <article
                  key={item.slug}
                  className="landing-app-card landing-app-card--muted"
                >
                  <div className="landing-app-card-top">
                    <span className="landing-app-icon">
                      <OfferingIcon slug={item.slug} />
                    </span>
                    <span className="landing-badge-coming-soon">
                      {copy.comingSoonBadge}
                    </span>
                  </div>
                  <h3>{locale === "ar" ? item.name_ar : item.name_en}</h3>
                  <p>
                    {locale === "ar"
                      ? item.description_ar
                      : item.description_en}
                  </p>
                </article>
              ))}
            </div>
          </section>

          <section
            aria-labelledby="waitlist-heading"
            className="landing-waitlist-card"
          >
            <h2 id="waitlist-heading">{copy.waitlistHeading}</h2>
            <form
              onSubmit={handleSubmit}
              noValidate
              className="landing-waitlist-form"
            >
              <div className="landing-field">
                <label htmlFor="waitlist-email">{copy.emailLabel}</label>
                <input
                  id="waitlist-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder={copy.emailPlaceholder}
                  required
                />
              </div>

              <div className="landing-field">
                <label htmlFor="waitlist-offering">{copy.offeringLabel}</label>
                <select
                  id="waitlist-offering"
                  name="offering_slug"
                  value={offeringSlug}
                  onChange={(event) => setOfferingSlug(event.target.value)}
                >
                  {comingSoonOfferings.map((item) => (
                    <option key={item.slug} value={item.slug}>
                      {locale === "ar" ? item.name_ar : item.name_en}
                    </option>
                  ))}
                </select>
              </div>

              <label
                htmlFor="waitlist-consent"
                className="landing-consent-label"
              >
                <input
                  id="waitlist-consent"
                  name="consent"
                  type="checkbox"
                  checked={consent}
                  onChange={(event) => setConsent(event.target.checked)}
                />
                <span>{copy.consentLabel}</span>
              </label>

              <p className="landing-privacy-note">{copy.privacyNotice}</p>

              {errorMessage ? (
                <p role="alert" className="landing-error">
                  {errorMessage}
                </p>
              ) : null}

              {successMessage ? (
                <p role="status" className="landing-success">
                  {successMessage}
                </p>
              ) : null}

              <button
                type="submit"
                disabled={submitting}
                className="modora-btn modora-btn-primary"
              >
                {submitting ? copy.submittingLabel : copy.submitLabel}
              </button>
            </form>
          </section>
        </>
      ) : null}
    </div>
  );
}
