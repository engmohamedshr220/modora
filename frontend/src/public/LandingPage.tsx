import { useEffect, useState, type FormEvent } from "react";
import type { Locale } from "../i18n/messages";
import {
  fetchPublicOfferings,
  submitWaitlist,
  WaitlistApiError,
  type PublicOffering,
} from "./waitlistApi";

const copyByLocale = {
  en: {
    eyebrow: "Solo Appointment Platform",
    heroTitle: "Run your bookings with clarity and confidence",
    heroBody:
      "Modora currently offers verified solo appointment scheduling with a public booking page, approvals, rescheduling, and email confirmations.",
    ctaRegister: "Create an account",
    ctaSignIn: "Sign in",
    availableHeading: "Available now",
    availableBadge: "Available",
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
    eyebrow: "منصة مواعيد المستقلين",
    heroTitle: "أدر حجوزاتك بوضوح وثقة",
    heroBody:
      "توفر مودورا حالياً جدولة مواعيد المستقلين مع صفحة حجز عامة والموافقات وإعادة الجدولة والتأكيدات عبر البريد الإلكتروني.",
    ctaRegister: "إنشاء حساب",
    ctaSignIn: "تسجيل الدخول",
    availableHeading: "متاح الآن",
    availableBadge: "متاح",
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
    <div style={{ display: "grid", gap: "2.5rem", minInlineSize: 0 }}>
      <section
        aria-labelledby="landing-hero-title"
        style={{ display: "grid", gap: "1rem" }}
      >
        <p style={{ margin: 0, color: "#203c78", fontWeight: 700 }}>
          {copy.eyebrow}
        </p>
        <h1 id="landing-hero-title">{copy.heroTitle}</h1>
        <p style={{ margin: 0, maxInlineSize: "62ch", color: "#394861" }}>
          {copy.heroBody}
        </p>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "0.75rem" }}>
          <a
            href="/register"
            style={{
              display: "inline-flex",
              alignItems: "center",
              minBlockSize: "44px",
              paddingInline: "1.25rem",
              borderRadius: "0.5rem",
              background: "#203c78",
              color: "#ffffff",
              fontWeight: 600,
              textDecoration: "none",
            }}
          >
            {copy.ctaRegister}
          </a>
          <a
            href="/sign-in"
            style={{
              display: "inline-flex",
              alignItems: "center",
              minBlockSize: "44px",
              paddingInline: "1.25rem",
              borderRadius: "0.5rem",
              border: "2px solid #203c78",
              color: "#203c78",
              fontWeight: 600,
              textDecoration: "none",
            }}
          >
            {copy.ctaSignIn}
          </a>
        </div>
      </section>

      {loadFailed ? (
        <p role="alert" style={{ color: "#9b1c1c" }}>
          {copy.loadError}
        </p>
      ) : null}

      <section
        aria-labelledby="available-heading"
        style={{ display: "grid", gap: "1rem" }}
      >
        <h2 id="available-heading" style={{ margin: 0 }}>
          {copy.availableHeading}
        </h2>
        <div
          style={{
            display: "grid",
            gridTemplateColumns:
              "repeat(auto-fit, minmax(min(100%, 18rem), 1fr))",
            gap: "1rem",
          }}
        >
          {availableOfferings.map((item) => (
            <article
              key={item.slug}
              style={{
                background: "#ffffff",
                border: "2px solid #203c78",
                borderRadius: "0.75rem",
                padding: "1.25rem",
                display: "grid",
                gap: "0.5rem",
              }}
            >
              <span
                style={{
                  justifySelf: "start",
                  paddingInline: "0.625rem",
                  paddingBlock: "0.125rem",
                  borderRadius: "999px",
                  background: "#e6f4ea",
                  color: "#137333",
                  fontSize: "0.875rem",
                  fontWeight: 700,
                }}
              >
                {copy.availableBadge}
              </span>
              <h3 style={{ margin: 0 }}>
                {locale === "ar" ? item.name_ar : item.name_en}
              </h3>
              <p style={{ margin: 0, color: "#394861" }}>
                {locale === "ar" ? item.description_ar : item.description_en}
              </p>
            </article>
          ))}
        </div>
      </section>

      <section
        aria-labelledby="coming-soon-heading"
        style={{ display: "grid", gap: "1rem" }}
      >
        <h2 id="coming-soon-heading" style={{ margin: 0 }}>
          {copy.comingSoonHeading}
        </h2>
        <p style={{ margin: 0, color: "#394861" }}>{copy.comingSoonIntro}</p>
        <div
          style={{
            display: "grid",
            gridTemplateColumns:
              "repeat(auto-fit, minmax(min(100%, 16rem), 1fr))",
            gap: "1rem",
          }}
        >
          {comingSoonOfferings.map((item) => (
            <article
              key={item.slug}
              style={{
                background: "#ffffff",
                border: "1px solid #d5dce8",
                borderRadius: "0.75rem",
                padding: "1rem",
                display: "grid",
                gap: "0.5rem",
              }}
            >
              <span
                style={{
                  justifySelf: "start",
                  paddingInline: "0.625rem",
                  paddingBlock: "0.125rem",
                  borderRadius: "999px",
                  background: "#eef2ff",
                  color: "#203c78",
                  fontSize: "0.8125rem",
                  fontWeight: 700,
                }}
              >
                {copy.comingSoonBadge}
              </span>
              <h3 style={{ margin: 0 }}>
                {locale === "ar" ? item.name_ar : item.name_en}
              </h3>
              <p style={{ margin: 0, color: "#394861", fontSize: "0.9375rem" }}>
                {locale === "ar" ? item.description_ar : item.description_en}
              </p>
            </article>
          ))}
        </div>
      </section>

      <section
        aria-labelledby="waitlist-heading"
        style={{
          background: "#ffffff",
          border: "1px solid #d5dce8",
          borderRadius: "0.75rem",
          padding: "clamp(1rem, 3vw, 2rem)",
          display: "grid",
          gap: "1rem",
          maxInlineSize: "38rem",
        }}
      >
        <h2 id="waitlist-heading" style={{ margin: 0 }}>
          {copy.waitlistHeading}
        </h2>
        <form
          onSubmit={handleSubmit}
          noValidate
          style={{ display: "grid", gap: "1rem" }}
        >
          <div style={{ display: "grid", gap: "0.375rem" }}>
            <label htmlFor="waitlist-email" style={{ fontWeight: 600 }}>
              {copy.emailLabel}
            </label>
            <input
              id="waitlist-email"
              name="email"
              type="email"
              autoComplete="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder={copy.emailPlaceholder}
              required
              style={{
                minBlockSize: "44px",
                paddingInline: "0.75rem",
                border: "1px solid #697991",
                borderRadius: "0.5rem",
                font: "inherit",
              }}
            />
          </div>

          <div style={{ display: "grid", gap: "0.375rem" }}>
            <label htmlFor="waitlist-offering" style={{ fontWeight: 600 }}>
              {copy.offeringLabel}
            </label>
            <select
              id="waitlist-offering"
              name="offering_slug"
              value={offeringSlug}
              onChange={(event) => setOfferingSlug(event.target.value)}
              style={{
                minBlockSize: "44px",
                paddingInline: "0.75rem",
                border: "1px solid #697991",
                borderRadius: "0.5rem",
                font: "inherit",
                background: "#ffffff",
              }}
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
            style={{
              display: "flex",
              alignItems: "flex-start",
              gap: "0.625rem",
              cursor: "pointer",
            }}
          >
            <input
              id="waitlist-consent"
              name="consent"
              type="checkbox"
              checked={consent}
              onChange={(event) => setConsent(event.target.checked)}
              style={{
                inlineSize: "1.25rem",
                blockSize: "1.25rem",
                marginTop: "0.125rem",
              }}
            />
            <span>{copy.consentLabel}</span>
          </label>

          <p style={{ margin: 0, fontSize: "0.875rem", color: "#4b5a73" }}>
            {copy.privacyNotice}
          </p>

          {errorMessage ? (
            <p
              role="alert"
              style={{ margin: 0, color: "#9b1c1c", fontWeight: 600 }}
            >
              {errorMessage}
            </p>
          ) : null}

          {successMessage ? (
            <p
              role="status"
              style={{ margin: 0, color: "#137333", fontWeight: 600 }}
            >
              {successMessage}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={submitting}
            style={{ justifySelf: "start" }}
          >
            {submitting ? copy.submittingLabel : copy.submitLabel}
          </button>
        </form>
      </section>
    </div>
  );
}
