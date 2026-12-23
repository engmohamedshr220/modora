import { expect, test } from "@playwright/test";

for (const locale of ["en", "ar"] as const) {
  for (const width of [320, 1280]) {
    test(`registration ${locale} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      const calls: string[] = [];
      await page.route("**/v1/identity/registrations/*", async (route) => {
        const operation = new URL(route.request().url()).pathname
          .split("/")
          .pop()!;
        calls.push(operation);
        await route.fulfill({
          status: operation === "complete" ? 201 : 202,
          json: { status: operation === "complete" ? "verified" : "accepted" },
        });
      });
      await page.goto("/register");
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();
      await expect(page.locator("html")).toHaveAttribute(
        "dir",
        locale === "en" ? "ltr" : "rtl",
      );
      await page
        .getByLabel(locale === "en" ? "Email address" : "البريد الإلكتروني")
        .fill("person@example.com");
      await page
        .getByLabel(locale === "en" ? "Email address" : "البريد الإلكتروني")
        .press("Enter");
      await expect(
        page.getByLabel(locale === "en" ? "Verification code" : "رمز التحقق"),
      ).toBeVisible();
      await page
        .getByRole("button", { name: locale === "en" ? "العربية" : "English" })
        .click();
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();
      await page
        .getByLabel(locale === "en" ? "Verification code" : "رمز التحقق")
        .fill("x".repeat(24));
      await page
        .getByLabel(locale === "en" ? "Password" : "كلمة المرور", {
          exact: true,
        })
        .fill("a long uncommon phrase 123");
      await page
        .getByLabel(locale === "en" ? "Password" : "كلمة المرور", {
          exact: true,
        })
        .press("Enter");
      await expect(
        page.getByRole("heading", {
          name: locale === "en" ? "Account verified" : "تم التحقق من الحساب",
        }),
      ).toBeVisible();
      expect(calls).toEqual(["request", "complete"]);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      ).toBeTruthy();
    });
  }
}

test("resend and address correction clear secrets", async ({ page }) => {
  await page.clock.install();
  const calls: string[] = [];
  await page.route("**/v1/identity/registrations/*", async (route) => {
    calls.push(new URL(route.request().url()).pathname.split("/").pop()!);
    await route.fulfill({ status: 202, json: { status: "accepted" } });
  });
  await page.goto("/register");
  await page.getByRole("button", { name: "English" }).click();
  await page.getByLabel("Email address").fill("person@example.com");
  await page.getByRole("button", { name: "Send verification code" }).click();
  await page.getByLabel("Verification code").fill("x".repeat(24));
  await page
    .getByLabel("Password", { exact: true })
    .fill("a long uncommon phrase 123");
  await expect(
    page.getByRole("button", { name: /Resend code/ }),
  ).toBeDisabled();
  await page.clock.fastForward(61_000);
  await page.getByRole("button", { name: /Resend code/ }).click();
  await expect(page.getByLabel("Verification code")).toHaveValue("");
  await page.getByLabel("Verification code").fill("y".repeat(24));
  await page.getByRole("button", { name: "Change email" }).click();
  await expect(page.getByLabel("Email address")).toHaveValue(
    "person@example.com",
  );
  expect(calls).toEqual(["request", "resend"]);
});
