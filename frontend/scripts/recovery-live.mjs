const check = (condition) => {
  if (!condition) throw new Error("Recovery walkthrough failed");
};

const names = {
  en: {
    language: "English",
    email: "Email address",
    password: "Password",
    code: "Recovery code",
    next: "New password",
    confirmation: "Confirm password",
    request: "Send recovery code",
    reset: "Reset password",
    done: "Password reset",
    account: "Your account",
    out: "Sign out",
    forgot: "Forgot password?",
    signIn: "Sign in",
    resend: "Send another code",
  },
  ar: {
    language: "العربية",
    email: "البريد الإلكتروني",
    password: "كلمة المرور",
    code: "رمز الاستعادة",
    next: "كلمة المرور الجديدة",
    confirmation: "تأكيد كلمة المرور",
    request: "إرسال رمز الاستعادة",
    reset: "إعادة تعيين كلمة المرور",
    done: "تم تغيير كلمة المرور",
    account: "حسابك",
    out: "تسجيل الخروج",
    forgot: "نسيت كلمة المرور؟",
    signIn: "تسجيل الدخول",
    resend: "إرسال رمز آخر",
  },
};

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function mailFor(email, kind, previous = new Set()) {
  const mailbox = process.env.MODORA_LIVE_MAIL;
  check(/^http:\/\/127\.0\.0\.1:[0-9]+$/.test(mailbox || ""));
  const deadline = Date.now() + 90000;
  while (Date.now() < deadline) {
    const list = await (await fetch(mailbox + "/api/v1/messages")).json();
    for (const item of list.messages || []) {
      if (previous.has(item.ID) || !item.To?.some((to) => to.Address === email))
        continue;
      const message = await (
        await fetch(mailbox + "/api/v1/message/" + item.ID)
      ).json();
      const isCode = /r_[A-Za-z0-9_-]{24}/.test(message.Text || "");
      const isNotice = /password was reset|تم تغيير كلمة مرور/.test(
        message.Subject || "",
      );
      if ((kind === "code" && isCode) || (kind === "notice" && isNotice))
        return message;
    }
    await sleep(1000);
  }
  throw new Error("Recovery mail timeout");
}

function codeFrom(message) {
  const code = message.Text?.match(/r_[A-Za-z0-9_-]{24}/)?.[0];
  check(Boolean(code));
  return code;
}

async function current(page, origin) {
  return (
    await page.request.get(origin + "/v1/identity/sessions/current")
  ).status();
}

async function login(page, origin, email, password, locale, success = true) {
  const copy = names[locale];
  await page.goto(origin + "/sign-in");
  await page.getByRole("button", { name: copy.language }).click();
  await page.getByLabel(copy.email).fill(email);
  await page.getByLabel(copy.password, { exact: true }).fill(password);
  await page.getByLabel(copy.password, { exact: true }).press("Enter");
  if (success)
    await page.getByRole("heading", { name: copy.account }).waitFor();
  else await page.getByRole("alert").waitFor();
}

async function issue(page, origin, email, locale) {
  const copy = names[locale];
  await page.goto(origin + "/sign-in");
  await page.getByRole("button", { name: copy.language }).click();
  await page.getByRole("link", { name: copy.forgot }).press("Enter");
  await page.getByLabel(copy.email).fill(email);
  await page.getByLabel(copy.email).press("Enter");
  await page.getByLabel(copy.code).waitFor();
}

async function complete(page, code, password, locale, success = true) {
  const copy = names[locale];
  await page.getByLabel(copy.code).fill(code);
  await page.getByLabel(copy.next, { exact: true }).fill(password);
  await page.getByLabel(copy.confirmation).fill(password);
  await page.getByLabel(copy.confirmation).press("Enter");
  if (success) await page.getByRole("heading", { name: copy.done }).waitFor();
  else await page.getByRole("alert").waitFor();
}

async function signOut(page, locale) {
  await page
    .getByRole("button", { name: names[locale].out, exact: true })
    .click();
  await page.waitForURL("**/sign-in");
}

export async function recoveryProtectionWalkthrough(
  browser,
  origin,
  emails,
  password,
) {
  check(/^http:\/\/127\.0\.0\.1:[0-9]+$/.test(origin) && emails.length >= 2);
  const contexts = await Promise.all(
    [0, 1, 2, 3].map(() => browser.newContext()),
  );
  try {
    const pages = await Promise.all(
      contexts.map((context) => context.newPage()),
    );
    await login(pages[0], origin, emails[0], password, "en");
    await login(pages[1], origin, emails[0], password, "en");
    await login(pages[2], origin, emails[1], password, "en");
    await issue(pages[3], origin, emails[0], "ar");
    check(
      (
        await Promise.all(
          pages.slice(0, 3).map((page) => current(page, origin)),
        )
      ).every((status) => status === 200),
    );
    const code = codeFrom(await mailFor(emails[0], "code"));
    const replacement = "a distinct recovery synthetic phrase 789";
    await complete(pages[3], code, replacement, "ar");
    check(
      (
        await Promise.all(
          pages.slice(0, 2).map((page) => current(page, origin)),
        )
      ).every((status) => status === 401),
    );
    check((await current(pages[2], origin)) === 200);
    check((await current(pages[3], origin)) === 401);
    check(
      !(await contexts[3].cookies()).some(
        (cookie) => cookie.name === "modora_session",
      ),
    );
    const notice = await mailFor(emails[0], "notice");
    check(
      /[\u0600-\u06ff]/.test(notice.Subject) &&
        !notice.Text.includes(replacement) &&
        !notice.Text.includes(code),
    );
    check(
      notice.ReplyTo?.some(
        (address) => address.Address === "support@modora.test",
      ),
    );
    await signOut(pages[2], "en");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
  console.log(
    "Live recovery protection passed across three existing sessions.",
  );
}

export {
  check,
  codeFrom,
  complete,
  issue,
  login,
  mailFor,
  names,
  signOut,
  sleep,
};

export async function recoveryWalkthrough(browser, origin, emails, password) {
  check(emails.length === 6);
  const replacement = "a distinct recovery synthetic phrase 789";
  let index = 0;
  for (const locale of ["en", "ar"]) {
    for (const width of [320, 1280]) {
      const context = await browser.newContext({
        viewport: { width, height: 800 },
      });
      try {
        const page = await context.newPage();
        const email = emails[index];
        await issue(page, origin, email, locale);
        const message = await mailFor(email, "code");
        check(
          locale === "ar"
            ? /[\u0600-\u06ff]/.test(message.Subject)
            : /recovery code/i.test(message.Subject),
        );
        let code = codeFrom(message);
        if (index === 0) {
          await sleep(61000);
          await page
            .getByRole("button", { name: names[locale].resend })
            .click();
          const next = await mailFor(email, "code", new Set([message.ID]));
          const newCode = codeFrom(next);
          check(newCode !== code);
          await complete(page, code, replacement, locale, false);
          code = newCode;
        }
        await complete(page, code, replacement, locale);
        check(
          !(await context.cookies()).some(
            (cookie) => cookie.name === "modora_session",
          ),
        );
        const notice = await mailFor(email, "notice");
        check(
          locale === "ar"
            ? /[\u0600-\u06ff]/.test(notice.Subject)
            : /password was reset/i.test(notice.Subject),
        );
        check(
          notice.ReplyTo?.some(
            (address) => address.Address === "support@modora.test",
          ),
        );
        check(
          !notice.Text.includes(code) && !notice.Text.includes(replacement),
        );
        await login(page, origin, email, password, locale, false);
        await login(page, origin, email, replacement, locale);
        check(
          await page.evaluate(
            () => document.documentElement.scrollWidth <= innerWidth,
          ),
        );
        await signOut(page, locale);
        index++;
      } finally {
        await context.close();
      }
    }
  }
  await recoveryProtectionWalkthrough(
    browser,
    origin,
    emails.slice(4),
    password,
  );
  console.log(
    "Live recovery passed in four locale and viewport combinations, including replacement.",
  );
}
