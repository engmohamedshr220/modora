import { expect, test, type Page } from "@playwright/test";

test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");

function fixtureValue(key: string) {
  const value = process.env[key];
  if (!value) throw new Error(`Missing public booking fixture ${key}`);
  return value;
}

function matches(path: string, method: string) {
  return (response: { url(): string; request(): { method(): string } }) =>
    new URL(response.url()).pathname === path &&
    response.request().method() === method;
}

async function chooseAppointment(page: Page, slug: string, weeksAhead: number) {
  const start = new Date(
    fixtureValue("MODORA_AVAILABILITY_TEST_DATE") + "T00:00:00Z",
  );
  start.setUTCDate(start.getUTCDate() + weeksAhead * 7);
  const date = start.toISOString().slice(0, 10);
  const offering = page.getByTestId("public-booking-offering");
  await expect(offering.locator("option").nth(1)).toBeAttached();
  await offering.selectOption({ index: 1 });
  await page.getByTestId("public-booking-date").fill(date);
  const availability = page.waitForResponse(
    matches(`/v1/public/profiles/${slug}/appointment_availability`, "GET"),
  );
  await page.getByTestId("public-booking-check").click();
  const response = await availability;
  expect(response.status()).toBe(200);
  const slots = (await response.json()) as {
    slots: Array<{ starts_at: string }>;
  };
  const first = slots.slots[0];
  if (!first) throw new Error("No time in synthetic public schedule");
  const button = page.getByTestId("public-booking-slot-0");
  await expect(button.locator("time").first()).toHaveAttribute(
    "datetime",
    first.starts_at,
  );
  await button.click();
  return first.starts_at;
}

test("books a public appointment as a guest in English", async ({ page }) => {
  const slug = fixtureValue("MODORA_PUBLIC_TEST_GUEST_SLUG");
  await page.goto(`/p/${slug}`);
  const selected = await chooseAppointment(page, slug, 0);
  const guest = page.getByTestId("public-booking-guest");
  if (await guest.isVisible()) await guest.click();
  await page.getByTestId("public-booking-name").fill("Synthetic Public Guest");
  await page
    .getByTestId("public-booking-email")
    .fill("public-guest@example.invalid");

  const created = page.waitForResponse(
    matches(`/v1/public/profiles/${slug}/appointments`, "POST"),
  );
  await page.getByTestId("public-booking-submit").click();
  const response = await created;
  expect(response.status()).toBe(201);
  expect(response.headers()["cache-control"]).toBe("no-store");
  const receipt = await response.json();
  expect(receipt).toMatchObject({
    status: "confirmed",
    starts_at: selected,
    approval_expires_at: null,
  });
  expect(receipt).not.toHaveProperty("management_code");
  expect(receipt).not.toHaveProperty("customer_id");
  await expect(page.getByTestId("public-booking-receipt")).toContainText(
    receipt.id,
  );
  const code = page.getByTestId("public-booking-code");
  await expect(code).toBeVisible();
  await expect(code).toContainText(/^[a-f0-9]{64}$/);
  expect(page.url()).toMatch(new RegExp(`/p/${slug}$`));
});

test("signs in from the public profile and receives an approval deadline in Arabic", async ({
  page,
}) => {
  const slug = fixtureValue("MODORA_PUBLIC_TEST_ACCOUNT_SLUG");
  await page.setViewportSize({ width: 320, height: 800 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await page.goto(`/p/${slug}`);
  await chooseAppointment(page, slug, 3);
  await page.getByTestId("public-booking-sign-in").click();
  await expect(page).toHaveURL(/\/sign-in\?/);
  await page
    .getByLabel("البريد الإلكتروني", { exact: true })
    .fill(fixtureValue("MODORA_PUBLIC_TEST_VISITOR_EMAIL"));
  await page
    .getByLabel("كلمة المرور", { exact: true })
    .fill(fixtureValue("MODORA_PUBLIC_TEST_VISITOR_PASSWORD"));
  await page.getByRole("button", { name: "تسجيل الدخول", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`/p/${slug}$`));
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  const selected = await chooseAppointment(page, slug, 3);
  const account = page.getByTestId("public-booking-account");
  if (await account.isVisible()) await account.click();
  await expect(page.getByTestId("public-booking-guest")).toHaveCount(0);
  await page.getByTestId("public-booking-name").fill("زائر تجريبي");

  const created = page.waitForResponse(
    matches(`/v1/public/profiles/${slug}/appointments`, "POST"),
  );
  await page.getByTestId("public-booking-submit").click();
  const response = await created;
  expect(response.status()).toBe(201);
  const receipt = await response.json();
  expect(receipt).toMatchObject({ status: "requested", starts_at: selected });
  expect(Date.parse(receipt.approval_expires_at)).toBeLessThan(
    Date.parse(selected),
  );
  expect(Date.parse(receipt.approval_expires_at)).toBeGreaterThan(Date.now());
  expect(receipt).not.toHaveProperty("customer_id");
  const confirmation = page.getByTestId("public-booking-receipt");
  await expect(confirmation).toContainText(receipt.id);
  await expect(confirmation.locator("time").last()).toHaveAttribute(
    "datetime",
    receipt.approval_expires_at,
  );
  await expect(page.getByTestId("public-booking-code")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );

  await page.reload();
  await chooseAppointment(page, slug, 3).then((newStart) =>
    expect(newStart).not.toBe(selected),
  );
});
