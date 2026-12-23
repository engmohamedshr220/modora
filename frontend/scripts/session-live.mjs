const check = (condition) => {
  if (!condition) throw new Error("Session walkthrough failed");
};

const names = {
  en: {
    language: "English",
    email: "Email address",
    password: "Password",
    account: "Your account",
    stay: "Stay signed in",
    out: "Sign out",
    all: "Sign out everywhere",
    cancel: "Cancel",
    confirm: "Confirm",
  },
  ar: {
    language: "العربية",
    email: "البريد الإلكتروني",
    password: "كلمة المرور",
    account: "حسابك",
    stay: "البقاء مسجلاً للدخول",
    out: "تسجيل الخروج",
    all: "تسجيل الخروج من كل الأجهزة",
    cancel: "إلغاء",
    confirm: "تأكيد",
  },
};

async function current(page, origin) {
  const response = await page.request.get(
    origin + "/v1/identity/sessions/current",
  );
  return {
    status: response.status(),
    data: response.ok() ? await response.json() : null,
  };
}

async function login(page, origin, email, password, locale) {
  const copy = names[locale];
  await page.goto(origin + "/sign-in");
  await page.getByRole("button", { name: copy.language }).click();
  await page.getByLabel(copy.email).fill(email);
  const field = page.getByLabel(copy.password, { exact: true });
  await field.fill(password);
  await field.press("Enter");
  await page.getByRole("heading", { name: copy.account }).waitFor();
  await page.getByText(email, { exact: true }).waitFor();
  check(
    (await page.locator("html").getAttribute("dir")) ===
      (locale === "ar" ? "rtl" : "ltr"),
  );
}

// Called with synthetic accounts from the owned registration walkthrough.
export async function sessionWalkthrough(browser, origin, emails, password) {
  check(/^http:\/\/127\.0\.0\.1:[0-9]+$/.test(origin) && emails.length >= 4);
  let combinations = 0;
  for (const locale of ["en", "ar"]) {
    for (const width of [320, 1280]) {
      const context = await browser.newContext({
        viewport: { width, height: 800 },
      });
      try {
        const page = await context.newPage();
        const email = emails[combinations];
        await login(page, origin, email, password, locale);
        check(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        );
        const cookie = (await context.cookies()).find(
          (item) => item.name === "modora_session",
        );
        check(
          cookie &&
            cookie.httpOnly &&
            cookie.sameSite === "Lax" &&
            cookie.path === "/" &&
            cookie.domain === "127.0.0.1",
        );
        const before = await current(page, origin);
        check(before.status === 200 && before.data.account.email === email);
        await page.reload();
        await page.getByText(email, { exact: true }).waitFor();
        const after = await current(page, origin);
        check(
          after.data.idle_expires_at === before.data.idle_expires_at &&
            after.data.absolute_expires_at === before.data.absolute_expires_at,
        );
        const [activity] = await Promise.all([
          page.waitForResponse(
            (response) =>
              response.url().endsWith("/current/activity") &&
              response.request().method() === "POST",
          ),
          page.getByRole("button", { name: names[locale].stay }).click(),
        ]);
        check(activity.status() === 200);
        const continued = await current(page, origin);
        check(
          continued.data.absolute_expires_at ===
            before.data.absolute_expires_at &&
            Date.parse(continued.data.idle_expires_at) >
              Date.parse(before.data.idle_expires_at),
        );
        await page
          .getByRole("button", { name: names[locale].out, exact: true })
          .click();
        await page.waitForURL("**/sign-in");
        combinations++;
      } finally {
        await context.close();
      }
    }
  }
  const contexts = await Promise.all([0, 1, 2].map(() => browser.newContext()));
  try {
    const pages = await Promise.all(
      contexts.map((context) => context.newPage()),
    );
    await login(pages[0], origin, emails[0], password, "en");
    await login(pages[1], origin, emails[0], password, "en");
    await login(pages[2], origin, emails[1], password, "en");
    const old = (await contexts[0].cookies()).find(
      (item) => item.name === "modora_session",
    ).value;
    await pages[0]
      .getByRole("button", { name: "Sign out", exact: true })
      .click();
    await pages[0].waitForURL("**/sign-in");
    const replay = await fetch(origin + "/v1/identity/sessions/current", {
      headers: { Cookie: "modora_session=" + old },
    });
    check(
      replay.status === 401 && (await current(pages[1], origin)).status === 200,
    );
    await login(pages[0], origin, emails[0], password, "en");
    await pages[1].getByRole("button", { name: "Sign out everywhere" }).click();
    await pages[1].getByRole("button", { name: "Cancel" }).click();
    check((await current(pages[0], origin)).status === 200);
    await pages[1].getByRole("button", { name: "Sign out everywhere" }).click();
    await pages[1].getByRole("button", { name: "Confirm" }).click();
    await pages[1].waitForURL("**/sign-in");
    check((await current(pages[0], origin)).status === 401);
    check((await current(pages[2], origin)).status === 200);
    await pages[2]
      .getByRole("button", { name: "Sign out", exact: true })
      .click();
    await pages[2].waitForURL("**/sign-in");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
  console.log(
    `Live sessions passed: ${combinations} locale/viewport combinations and three contexts.`,
  );
}
