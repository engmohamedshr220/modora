import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright";

const origin = process.env.MODORA_LIVE_ORIGIN;
const mailbox = process.env.MODORA_LIVE_MAIL;
const compose = JSON.parse(process.env.MODORA_LIVE_COMPOSE || "null");
function isLoopbackOrigin(value) {
  const match = /^http:\/\/127\.0\.0\.1:(\d{1,5})$/.exec(value ?? "");
  return (
    match !== null &&
    match[0] === value &&
    Number(match[1]) > 0 &&
    Number(match[1]) <= 65535
  );
}
if (
  !isLoopbackOrigin(origin) ||
  !isLoopbackOrigin(mailbox) ||
  !Array.isArray(compose) ||
  !compose.some((arg) => /^modora-reg-[a-f0-9]+$/.test(arg))
) {
  throw new Error("An owned loopback registration project is required.");
}

const password = "a long uncommon synthetic phrase 123";
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const address = () => `synthetic-${randomUUID()}@example.com`;
const check = (condition) => {
  if (!condition) throw new Error("check failed");
};
const command = (...args) =>
  execFileSync(compose[0], [...compose.slice(1), ...args], {
    stdio: "pipe",
    timeout: 60000,
  });

async function messageFor(email, timeout = 90000) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    try {
      const list = await (await fetch(mailbox + "/api/v1/messages")).json();
      const found = list.messages?.find((message) =>
        message.To?.some((to) => to.Address === email),
      );
      if (found)
        return await (
          await fetch(mailbox + "/api/v1/message/" + found.ID)
        ).json();
    } catch {
      /* Mailpit may still be starting. */
    }
    await sleep(1000);
  }
  throw new Error("mail timeout");
}

function codeFrom(message) {
  const code = message.Text?.split(/\r?\n/)
    .find((line) => /^[A-Za-z0-9_-]{24}$/.test(line.trim()))
    ?.trim();
  check(Boolean(code));
  return code;
}

async function open(browser, locale, width) {
  const page = await browser.newPage({ viewport: { width, height: 800 } });
  await page.goto(origin + "/register");
  await page
    .getByRole("button", { name: locale === "ar" ? "العربية" : "English" })
    .click();
  return page;
}

async function issue(page, email, locale) {
  await page
    .getByLabel(locale === "ar" ? "البريد الإلكتروني" : "Email address")
    .fill(email);
  await page
    .getByLabel(locale === "ar" ? "البريد الإلكتروني" : "Email address")
    .press("Enter");
  await page
    .getByLabel(locale === "ar" ? "رمز التحقق" : "Verification code")
    .waitFor();
}

async function complete(page, code, locale, pass = password) {
  await page
    .getByLabel(locale === "ar" ? "رمز التحقق" : "Verification code")
    .fill(code);
  await page
    .getByLabel(locale === "ar" ? "كلمة المرور" : "Password", { exact: true })
    .fill(pass);
  await Promise.all([
    page.waitForResponse((response) =>
      response.url().endsWith("/registrations/complete"),
    ),
    page
      .getByLabel(locale === "ar" ? "كلمة المرور" : "Password", { exact: true })
      .press("Enter"),
  ]);
}

let stage = "start";
const verifiedEmails = [];
const browser = await chromium.launch();
async function registrationWalkthrough() {
  const timings = [];
  for (const locale of ["en", "ar"]) {
    for (const width of [320, 1280]) {
      stage = `${locale} ${width}`;
      const started = Date.now();
      const page = await open(browser, locale, width);
      const email = address();
      await issue(page, email, locale);
      const message = await messageFor(email);
      check(
        locale === "ar"
          ? /[\u0600-\u06ff]/.test(message.Subject)
          : /verification/i.test(message.Subject),
      );
      await complete(page, codeFrom(message), locale);
      await page
        .getByRole("heading", {
          name: locale === "ar" ? "تم التحقق من الحساب" : "Account verified",
        })
        .waitFor();
      check(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      );
      check(
        !(await page.context().cookies()).some(
          (cookie) =>
            cookie.name === "sessionid" || cookie.name === "modora_session",
        ),
      );
      verifiedEmails.push(email);
      timings.push(`${stage}: ${Date.now() - started}ms`);
      await page.close();
    }
  }
  stage = "correction";
  const page = await open(browser, "en", 320);
  const wrong = address(),
    corrected = address();
  await issue(page, wrong, "en");
  const wrongCode = codeFrom(await messageFor(wrong));
  await page.getByRole("button", { name: "Change email" }).click();
  await issue(page, corrected, "en");
  const rightCode = codeFrom(await messageFor(corrected));
  await complete(page, wrongCode, "en");
  await page.getByRole("alert").waitFor();
  await complete(page, rightCode, "en", "short");
  await page.getByRole("alert").waitFor();
  await complete(page, rightCode, "en");
  await page.getByRole("heading", { name: "Account verified" }).waitFor();
  await page.close();

  stage = "mail outage";
  const recovery = await open(browser, "en", 1280);
  const email = address();
  command("stop", "mailpit");
  const issued = Date.now();
  try {
    await issue(recovery, email, "en");
    const deadline = Date.now() + 30000;
    let failedDelivery = false;
    while (Date.now() < deadline) {
      const result = command(
        "exec",
        "-T",
        "web",
        "python",
        "-c",
        "import os,sys; os.environ.setdefault('DJANGO_SETTINGS_MODULE','modora.settings'); import django; django.setup(); from apps.identity.models import EmailVerificationChallenge as C; print(C.objects.filter(canonical_email=sys.argv[1], delivery_state='pending', attempt_count__gte=1).exists())",
        email,
      );
      if (result.toString().trim() === "True") {
        failedDelivery = true;
        break;
      }
      await sleep(1000);
    }
    check(failedDelivery);
  } finally {
    command("start", "mailpit");
  }
  const first = codeFrom(await messageFor(email));
  await sleep(Math.max(0, 61000 - (Date.now() - issued)));
  await recovery.getByRole("button", { name: /Resend code/ }).click();
  const deadline = Date.now() + 60000;
  let replacement;
  while (Date.now() < deadline) {
    const list = await (await fetch(mailbox + "/api/v1/messages")).json();
    const messages =
      list.messages?.filter((item) =>
        item.To?.some((to) => to.Address === email),
      ) || [];
    if (messages.length > 1) {
      const candidate = codeFrom(
        await (
          await fetch(mailbox + "/api/v1/message/" + messages[0].ID)
        ).json(),
      );
      if (candidate !== first) {
        replacement = candidate;
        break;
      }
    }
    await sleep(1000);
  }
  check(Boolean(replacement));
  await complete(recovery, first, "en");
  await recovery.getByRole("alert").waitFor();
  await complete(recovery, replacement, "en");
  await recovery.getByRole("heading", { name: "Account verified" }).waitFor();
  await recovery.close();
  verifiedEmails.push(corrected, email);
  if (process.env.MODORA_LIVE_RECOVERY === "1") {
    stage = "account recovery";
    const { recoveryWalkthrough } = await import("./recovery-live.mjs");
    await recoveryWalkthrough(browser, origin, verifiedEmails, password);
  }
  if (process.env.MODORA_LIVE_WORKSPACE === "1") {
    stage = "workspace walkthrough";
    command(
      "exec",
      "-T",
      "web",
      "python",
      "-c",
      "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','modora.settings'); import django; django.setup(); " +
        "from apps.identity.models import PlatformAccount, PlatformSession; " +
        "assert PlatformAccount.objects.count() == 6; assert PlatformSession.objects.count() == 0",
    );
    const { workspaceWalkthrough } = await import("./workspace-live.mjs");
    await workspaceWalkthrough(browser, origin, verifiedEmails, password);
  }
  if (process.env.MODORA_LIVE_SESSIONS === "1") {
    stage = "session walkthrough";
    command(
      "exec",
      "-T",
      "web",
      "python",
      "-c",
      "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','modora.settings'); import django; django.setup(); " +
        "from apps.identity.models import PlatformAccount, PlatformSession; " +
        "from django.contrib.sessions.models import Session; " +
        "assert PlatformAccount.objects.count() == 6; assert PlatformSession.objects.count() == 0; assert Session.objects.count() == 0",
    );
    const { sessionWalkthrough } = await import("./session-live.mjs");
    await sessionWalkthrough(browser, origin, verifiedEmails, password);
  }
  console.log(
    "Live browser and mail passed: " +
      timings.join("; ") +
      "; correction and outage recovery passed.",
  );
}

try {
  if (process.env.MODORA_LIVE_SOLO_APPOINTMENT === "1") {
    stage = "solo owner registration";
    const page = await open(browser, "en", 1280);
    const email = address();
    await issue(page, email, "en");
    await complete(page, codeFrom(await messageFor(email)), "en");
    await page.getByRole("heading", { name: "Account verified" }).waitFor();
    await page.close();
    stage = "solo appointment walkthrough";
    const { soloAppointmentWalkthrough } =
      await import("./solo-appointment-live.mjs");
    await soloAppointmentWalkthrough(
      browser,
      origin,
      email,
      password,
      compose,
      command,
    );
  } else {
    await registrationWalkthrough();
  }
} catch (error) {
  const detail =
    stage === "solo appointment walkthrough" && error.code === "SOLO_CHECK"
      ? ` ${error.message}`
      : "";
  console.log("Live walkthrough failed at " + stage + "." + detail);
  process.exitCode = 1;
} finally {
  await browser.close();
}
