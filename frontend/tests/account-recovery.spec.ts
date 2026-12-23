import { expect, test } from "@playwright/test";

for (const locale of ["en", "ar"] as const) {
  for (const width of [320, 1280]) {
    test(`recovery ${locale} ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      const calls: string[] = [];
      await page.route("**/v1/identity/**", async (route) => {
        const path = new URL(route.request().url()).pathname;
        calls.push(path);
        if (path.endsWith("/csrf"))
          await route.fulfill({ json: { csrf_token: "synthetic" } });
        else if (path.endsWith("/current"))
          await route.fulfill({
            status: 401,
            json: { code: "authentication_required" },
          });
        else if (path.endsWith("/request"))
          await route.fulfill({ status: 202, json: { status: "accepted" } });
        else if (path.endsWith("/complete")) {
          const data = route.request().postDataJSON();
          await route.fulfill(
            data.password === data.password_confirmation
              ? { json: { status: "password_reset" } }
              : {
                  status: 400,
                  json: { code: "password_confirmation_mismatch" },
                },
          );
        } else await route.abort();
      });
      await page.goto("/sign-in");
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();
      await page
        .getByRole("link", {
          name: locale === "en" ? "Forgot password?" : "نسيت كلمة المرور؟",
        })
        .press("Enter");
      await page
        .getByLabel(locale === "en" ? "Email address" : "البريد الإلكتروني")
        .fill("person@example.com");
      await page
        .getByRole("button", {
          name: locale === "en" ? "Send recovery code" : "إرسال رمز الاستعادة",
        })
        .press("Enter");
      await expect(
        page.getByLabel(locale === "en" ? "Recovery code" : "رمز الاستعادة"),
      ).toBeVisible();
      const count = calls.length;
      await page
        .getByRole("button", { name: locale === "en" ? "العربية" : "English" })
        .click();
      expect(calls.length).toBe(count);
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();
      await page
        .getByLabel(locale === "en" ? "Recovery code" : "رمز الاستعادة")
        .fill("synthetic");
      await page
        .getByLabel(locale === "en" ? "New password" : "كلمة المرور الجديدة", {
          exact: true,
        })
        .fill("synthetic password");
      const confirmation = page.getByLabel(
        locale === "en" ? "Confirm password" : "تأكيد كلمة المرور",
      );
      await confirmation.fill("different");
      await confirmation.press("Enter");
      await expect(page.getByRole("alert")).toBeVisible();
      await confirmation.fill("synthetic password");
      await confirmation.press("Enter");
      await expect(
        page.getByRole("link", {
          name: locale === "en" ? "Sign in" : "تسجيل الدخول",
        }),
      ).toBeVisible();
    });
  }
}

test("resend, retry and address correction preserve the right fields", async ({
  page,
}) => {
  await page.clock.install();
  let resend = 0;
  await page.route("**/v1/identity/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/csrf"))
      await route.fulfill({ json: { csrf_token: "synthetic" } });
    else if (path.endsWith("/request"))
      await route.fulfill({ status: 202, json: { status: "accepted" } });
    else if (path.endsWith("/resend")) {
      resend++;
      await route.fulfill(
        resend === 1
          ? {
              status: 429,
              headers: { "Retry-After": "42" },
              json: { code: "rate_limited" },
            }
          : { status: 202, json: { status: "accepted" } },
      );
    } else await route.abort();
  });
  await page.goto("/recover-account");
  await page.getByRole("button", { name: "English" }).click();
  await page.getByLabel("Email address").fill("person@example.com");
  await page.getByRole("button", { name: "Send recovery code" }).click();
  const resendButton = page.getByRole("button", { name: "Send another code" });
  await expect(resendButton).toBeDisabled();
  await page.clock.fastForward(60000);
  await resendButton.click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(resendButton).toBeDisabled();
  await page.clock.fastForward(42000);
  await resendButton.click();
  await expect(resendButton).toBeDisabled();
  await page.getByLabel("Recovery code").fill("synthetic");
  await page
    .getByLabel("New password", { exact: true })
    .fill("synthetic password");
  await page.getByRole("button", { name: "Change email address" }).click();
  await expect(page.getByLabel("Email address")).toHaveValue(
    "person@example.com",
  );
  await page.getByRole("button", { name: "Send recovery code" }).click();
  await expect(page.getByLabel("Recovery code")).toHaveValue("");
  await expect(page.getByLabel("New password", { exact: true })).toHaveValue(
    "",
  );
});

test("editing during a pending reset ignores the stale response", async ({
  page,
}) => {
  let release: () => void = () => {};
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/v1/identity/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/csrf"))
      await route.fulfill({ json: { csrf_token: "synthetic" } });
    else if (path.endsWith("/request"))
      await route.fulfill({ status: 202, json: { status: "accepted" } });
    else if (path.endsWith("/complete")) {
      await pending;
      await route
        .fulfill({ json: { status: "password_reset" } })
        .catch(() => {});
    } else await route.abort();
  });
  await page.goto("/recover-account");
  await page.getByRole("button", { name: "English" }).click();
  await page.getByLabel("Email address").fill("person@example.com");
  await page.getByRole("button", { name: "Send recovery code" }).click();
  await page.getByLabel("Recovery code").fill("synthetic");
  await page
    .getByLabel("New password", { exact: true })
    .fill("synthetic password");
  await page.getByLabel("Confirm password").fill("synthetic password");
  await Promise.all([
    page.waitForRequest("**/v1/identity/recovery/complete"),
    page.getByRole("button", { name: "Reset password" }).click(),
  ]);
  await page.getByRole("button", { name: "Change email address" }).click();
  release();
  await expect(page.getByLabel("Email address")).toHaveValue(
    "person@example.com",
  );
  await expect(
    page.getByRole("heading", { name: "Password reset" }),
  ).toHaveCount(0);
});
