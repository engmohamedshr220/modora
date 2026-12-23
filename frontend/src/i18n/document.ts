import {
  directions,
  messages,
  registrationMessages,
  sessionMessages,
  type Locale,
} from "./messages";

export function applyDocumentLocale(
  locale: Locale,
  path = window.location.pathname,
) {
  document.documentElement.lang = locale;
  document.documentElement.dir = directions[locale];
  const session = sessionMessages[locale];
  document.title =
    path === "/register"
      ? registrationMessages[locale].title
      : path === "/sign-in"
        ? session.signInTitle
        : path === "/account"
          ? session.accountTitle
          : messages[locale].title;
}
