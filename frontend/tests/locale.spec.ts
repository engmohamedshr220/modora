import { expect, test, type Browser, type Page } from "@playwright/test";

type Locale = "en" | "ar";

async function expectLocale(page: Page, locale: Locale) {
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
  await expect(page.locator("html")).toHaveAttribute(
    "dir",
    locale === "ar" ? "rtl" : "ltr",
  );
  await expect(page).toHaveTitle(
    locale === "ar" ? "Modora | الرئيسية" : "Modora | Home",
  );
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(
    locale === "ar"
      ? "أدر عمليات عملك بوضوح وثقة"
      : "Run your business operations with clarity and confidence",
  );
  await expect(
    page.getByRole("button", { name: locale === "ar" ? "العربية" : "English" }),
  ).toHaveAttribute("aria-pressed", "true");
}

async function openContext(
  browser: Browser,
  origin: string,
  languages: string[],
  saved?: string,
) {
  const context = await browser.newContext({
    baseURL: origin,
    storageState: {
      cookies: [],
      origins: [
        {
          origin,
          localStorage:
            saved === undefined
              ? []
              : [{ name: "modora.locale", value: saved }],
        },
      ],
    },
  });
  await context.addInitScript(
    ({ languages }) => {
      Object.defineProperty(navigator, "languages", { get: () => languages });
      Object.defineProperty(navigator, "language", {
        get: () => languages[0] ?? "",
      });
      const observer = new MutationObserver(() => {
        if (document.querySelector("h1")) {
          const root = document.documentElement;
          root.dataset.firstShell = JSON.stringify([
            root.lang,
            root.dir,
            document.title,
          ]);
          observer.disconnect();
        }
      });
      observer.observe(document, { childList: true, subtree: true });
    },
    { languages },
  );
  return context;
}

for (const scenario of [
  {
    name: "saved choice wins",
    languages: ["en-US"],
    saved: "ar",
    expected: "ar",
  },
  {
    name: "Arabic regional preference",
    languages: ["ar-EG", "en-US"],
    expected: "ar",
  },
  {
    name: "English regional preference",
    languages: ["en-GB", "ar"],
    expected: "en",
  },
  {
    name: "later supported preference",
    languages: ["fr-FR", "ar-SA"],
    expected: "ar",
  },
  {
    name: "malformed tags are skipped",
    languages: ["ar_XX", "en-CA"],
    expected: "en",
  },
  {
    name: "unsupported preferences",
    languages: ["fr-FR", "de"],
    expected: "en",
  },
  { name: "empty preferences", languages: [], expected: "en" },
  {
    name: "invalid saved value",
    languages: ["ar"],
    saved: "AR",
    expected: "ar",
  },
  { name: "empty saved value", languages: ["ar"], saved: "", expected: "ar" },
] as const) {
  test(scenario.name, async ({ browser, baseURL }) => {
    const context = await openContext(
      browser,
      baseURL!,
      [...scenario.languages],
      "saved" in scenario ? scenario.saved : undefined,
    );
    const page = await context.newPage();
    await page.goto("/");
    await expectLocale(page, scenario.expected);
    await expect(page.locator("html")).toHaveAttribute(
      "data-first-shell",
      JSON.stringify([
        scenario.expected,
        scenario.expected === "ar" ? "rtl" : "ltr",
        scenario.expected === "ar" ? "Modora | الرئيسية" : "Modora | Home",
      ]),
    );
    await context.close();
  });
}

test("explicit choices survive reload and reopen", async ({
  browser,
  baseURL,
}) => {
  const context = await openContext(browser, baseURL!, ["en-US"]);
  let page = await context.newPage();
  await page.goto("/");
  await expectLocale(page, "en");
  await page.getByRole("button", { name: "English" }).click();
  expect(await page.evaluate(() => localStorage.getItem("modora.locale"))).toBe(
    "en",
  );
  await page.getByRole("button", { name: "العربية" }).click();
  await expectLocale(page, "ar");
  await page.reload();
  await expectLocale(page, "ar");
  await page.close();
  page = await context.newPage();
  await page.goto("/");
  await expectLocale(page, "ar");
  await context.close();
});

for (const failure of ["read", "write"] as const) {
  test(`storage ${failure} failure allows switching`, async ({
    browser,
    baseURL,
  }) => {
    const context = await openContext(browser, baseURL!, ["ar-EG"]);
    await context.addInitScript((failure) => {
      if (failure === "read") {
        Object.defineProperty(window, "localStorage", {
          get() {
            throw new DOMException("Storage blocked", "SecurityError");
          },
        });
      } else {
        Storage.prototype.setItem = () => {
          throw new DOMException("Storage full", "QuotaExceededError");
        };
      }
    }, failure);
    const page = await context.newPage();
    await page.goto("/");
    await expectLocale(page, "ar");
    await page.getByRole("button", { name: "English" }).click();
    await expectLocale(page, "en");
    await page.reload();
    await expectLocale(page, "ar");
    await context.close();
  });
}
