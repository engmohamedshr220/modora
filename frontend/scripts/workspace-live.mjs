import { isDeepStrictEqual } from "node:util";

const check = (condition) => {
  if (!condition) throw new Error("Workspace walkthrough failed");
};

async function login(page, origin, email, password, locale) {
  await page.goto(origin + "/sign-in");
  await page
    .getByRole("button", { name: locale === "ar" ? "العربية" : "English" })
    .click();
  await page
    .getByLabel(locale === "ar" ? "البريد الإلكتروني" : "Email address")
    .fill(email);
  const field = page.getByLabel(locale === "ar" ? "كلمة المرور" : "Password", {
    exact: true,
  });
  await field.fill(password);
  await field.press("Enter");
  await page
    .getByRole("link", { name: locale === "ar" ? "مساحة العمل" : "Workspace" })
    .click();
}

export async function workspaceWalkthrough(browser, origin, emails, password) {
  check(/^http:\/\/127\.0\.0\.1:[0-9]+$/.test(origin) && emails.length >= 2);
  let key, original, replay;
  const contexts = [];
  try {
    const first = await browser.newContext({
      viewport: { width: 320, height: 800 },
    });
    contexts.push(first);
    const page = await first.newPage();
    await login(page, origin, emails[0], password, "en");
    let dropped = false;
    await page.route("**/v1/workspaces", async (route) => {
      if (route.request().method() !== "POST") return route.continue();
      const supplied = route.request().headers()["idempotency-key"];
      if (key) check(key === supplied);
      key = supplied;
      if (!dropped) {
        dropped = true;
        const response = await route.fetch();
        check(response.status() === 201);
        original = await response.json();
        await route.abort();
      } else {
        const response = await route.fetch();
        replay = {
          status: response.status(),
          replayed: response.headers()["idempotent-replayed"],
          body: await response.json(),
        };
        await route.fulfill({ response });
      }
    });
    await page.getByLabel("Workspace name").fill("Synthetic clinic");
    await page.getByRole("button", { name: "Create workspace" }).click();
    await page.getByRole("button", { name: "Retry" }).click();
    await page.getByText(original.id, { exact: true }).waitFor();
    check(
      replay.status === 201 &&
        replay.replayed === "true" &&
        isDeepStrictEqual(replay.body, original),
    );
    // Open a second editor before the first save.
    const secondTab = await first.newPage();
    await secondTab.goto(origin + "/account/workspace");
    await secondTab.getByRole("button", { name: "Edit settings" }).click();
    await secondTab.getByLabel("Time zone").selectOption("Asia/Dubai");
    await page.getByRole("button", { name: "Edit settings" }).click();
    await page.getByLabel("Currency").selectOption("SAR");
    await page.getByRole("button", { name: "Save" }).click();
    await page.getByText("Settings saved.").waitFor();
    const review = secondTab.getByRole("button", {
      name: "Apply my changes to the latest settings",
    });
    const save = secondTab.getByRole("button", { name: "Save" });
    if (await save.isVisible()) await save.click();
    await review.waitFor();
    await review.click();
    check((await secondTab.getByLabel("Currency").inputValue()) === "SAR");
    await secondTab.getByRole("button", { name: "Save" }).click();
    await secondTab.getByText("Settings saved.").waitFor();

    await page.reload();
    await page.getByText("Dubai", { exact: true }).waitFor();

    // Commit the next edit on the server, then drop its response.
    await page.route("**/v1/workspaces/current", async (route) => {
      if (route.request().method() !== "PATCH") return route.continue();
      const response = await route.fetch();
      if (response.status() !== 200)
        throw new Error(`Settings PATCH returned ${response.status()}`);
      await route.abort();
    });
    await page.getByRole("button", { name: "Edit settings" }).click();
    await page.getByLabel("Currency").selectOption("USD");
    await page.getByRole("button", { name: "Save" }).click();
    await page.getByText("Settings saved.").waitFor();
    await page.reload();
    await page.getByText("US dollar (USD)").waitFor();

    const proof = await page.request.get(origin + "/v1/identity/sessions/csrf");
    const csrf = (await proof.json()).csrf_token;
    const replayAfterEdit = await page.request.post(origin + "/v1/workspaces", {
      headers: { Origin: origin, "X-CSRFToken": csrf, "Idempotency-Key": key },
      data: { name: "Synthetic clinic", default_locale: "en" },
    });
    check(
      replayAfterEdit.status() === 201 &&
        replayAfterEdit.headers()["idempotent-replayed"] === "true",
    );
    check(isDeepStrictEqual(await replayAfterEdit.json(), original));
    await page.goto(origin + "/account");
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await page.waitForURL("**/sign-in");
    await secondTab.evaluate(() => window.dispatchEvent(new Event("focus")));
    await secondTab.waitForURL("**/sign-in");
    await page.goto(origin + "/account/workspace");
    await page.waitForURL("**/sign-in");
    await login(page, origin, emails[0], password, "en");
    await page.getByText(original.id, { exact: true }).waitFor();
    await page.goto(origin + "/account");
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await page.waitForURL("**/sign-in");

    const second = await browser.newContext({
      viewport: { width: 1280, height: 800 },
    });
    contexts.push(second);
    const other = await second.newPage();
    await login(other, origin, emails[1], password, "ar");
    await other.route("**/v1/workspaces", async (route) => {
      if (route.request().method() === "POST") {
        await route.continue({
          headers: { ...route.request().headers(), "idempotency-key": key },
        });
      } else await route.continue();
    });
    await other.getByLabel("اسم مساحة العمل").fill("عيادة تجريبية");
    const [response] = await Promise.all([
      other.waitForResponse(
        (r) =>
          r.url().endsWith("/v1/workspaces") && r.request().method() === "POST",
      ),
      other.getByRole("button", { name: "إنشاء مساحة العمل" }).click(),
    ]);
    check(response.status() === 201);
    const saved = await response.json();
    check(saved.id !== original.id);
    const hidden = await other.request.get(origin + "/v1/workspaces/current", {
      headers: { "Modora-Workspace": original.id },
    });
    check(hidden.status() === 404);
    await other.getByRole("button", { name: "تعديل الإعدادات" }).click();
    await other.getByLabel("العملة").selectOption("AED");
    await other.getByRole("button", { name: "حفظ", exact: true }).click();
    await other.getByText("تم حفظ الإعدادات.").waitFor();

    await other.getByText(saved.id, { exact: true }).waitFor();
    await other.reload();
    await other.getByText(saved.id, { exact: true }).waitFor();
    await other.goto(origin + "/account");
    await other
      .getByRole("button", { name: "تسجيل الخروج", exact: true })
      .click();
    await other.waitForURL("**/sign-in");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
}
