import { useState } from "react";
import { applyDocumentLocale } from "./i18n/document";
import { saveLocale } from "./i18n/locale";
import { directions, locales, messages, type Locale } from "./i18n/messages";
import { RecoveryPage } from "./recovery/RecoveryPage";
import { RegistrationPage } from "./registration/RegistrationPage";
import { SignInPage } from "./session/SignInPage";
import { AccountPage } from "./session/AccountPage";
import { LandingPage } from "./public/LandingPage";
import { PublicProfilePage } from "./public/PublicProfilePage";
import { AcceptInvitationPage } from "./workspaces/AcceptInvitationPage";
import { WorkspacePage } from "./workspaces/WorkspacePage";
import "./styles.css";

const languageNames: Record<Locale, string> = {
  en: "English",
  ar: "العربية",
};

export function App({ initialLocale }: { initialLocale: Locale }) {
  const [locale, setLocale] = useState(initialLocale);
  const copy = messages[locale];
  const path = window.location.pathname;
  const publicMatch = path.match(/^\/p\/([^/]+)\/?$/);

  function selectLocale(next: Locale) {
    applyDocumentLocale(next);
    setLocale(next);
    saveLocale(next);
  }

  const isWorkspacePath = path === "/account/workspace";

  return (
    <>
      <header className="site-header">
        <div
          className={
            isWorkspacePath
              ? "header-content header-content--wide"
              : "header-content"
          }
        >
          <div className="brand" lang="en" dir="ltr">
            <svg className="brand-mark" viewBox="0 0 32 32" aria-hidden="true">
              <rect width="32" height="32" rx="8" fill="currentColor" />
              <path d="M7 23V9h4l5 8 5-8h4v14h-4v-8l-5 8-5-8v8z" fill="white" />
            </svg>
            <span>Modora</span>
          </div>
          <div
            className="language-group"
            role="group"
            aria-labelledby="language-label"
          >
            <span id="language-label" className="language-label">
              {copy.languageLabel}
            </span>
            <div className="language-options">
              {locales.map((choice) => (
                <button
                  key={choice}
                  type="button"
                  lang={choice}
                  dir={directions[choice]}
                  aria-pressed={locale === choice}
                  onClick={() => selectLocale(choice)}
                >
                  {languageNames[choice]}
                </button>
              ))}
            </div>
          </div>
        </div>
      </header>
      <main
        className={
          isWorkspacePath
            ? "page-content page-content--workspace"
            : "page-content"
        }
      >
        {publicMatch ? (
          <PublicProfilePage
            locale={locale}
            slug={decodeURIComponent(publicMatch[1])}
          />
        ) : path === "/recover-account" ? (
          <RecoveryPage locale={locale} />
        ) : path === "/accept-invitation" ? (
          <AcceptInvitationPage locale={locale} />
        ) : path === "/sign-in" ? (
          <SignInPage locale={locale} />
        ) : path === "/account/workspace" ? (
          <WorkspacePage locale={locale} />
        ) : path === "/account" ? (
          <AccountPage key={locale} locale={locale} />
        ) : path === "/register" ? (
          <RegistrationPage locale={locale} />
        ) : (
          <LandingPage locale={locale} />
        )}
      </main>
    </>
  );
}
