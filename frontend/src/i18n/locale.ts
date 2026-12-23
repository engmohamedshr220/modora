import type { Locale } from "./messages";

const preferenceKey = "modora.locale";

function isLocale(value: unknown): value is Locale {
  return value === "en" || value === "ar";
}

function readPreference(): Locale | undefined {
  try {
    const value = window.localStorage.getItem(preferenceKey);
    return isLocale(value) ? value : undefined;
  } catch {
    return undefined;
  }
}

function supportedLanguage(tag: string): Locale | undefined {
  try {
    const [canonical] = Intl.getCanonicalLocales(tag);
    const primary = canonical?.split("-")[0];
    return isLocale(primary) ? primary : undefined;
  } catch {
    return undefined;
  }
}

export function resolveLocale(): Locale {
  const saved = readPreference();
  if (saved) return saved;

  const languages = navigator.languages?.length
    ? navigator.languages
    : [navigator.language];
  for (const language of languages) {
    const supported = supportedLanguage(language);
    if (supported) return supported;
  }
  return "en";
}

export function saveLocale(locale: Locale) {
  try {
    window.localStorage.setItem(preferenceKey, locale);
  } catch {
    // The current page can still use the selected language.
  }
}
