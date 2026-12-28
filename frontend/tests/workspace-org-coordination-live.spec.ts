import { expect, test } from "@playwright/test";

test("real staging room, waitlist promotion and transfer", async ({ page }) => {
  test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");
  const email = process.env.MODORA_SCHEDULE_TEST_EMAIL;
  const password = process.env.MODORA_SCHEDULE_TEST_PASSWORD;
  const customer = process.env.MODORA_SCHEDULE_TEST_CUSTOMER;
  const service = process.env.MODORA_SCHEDULE_TEST_SERVICE;
  const provider = process.env.MODORA_AVAILABILITY_TEST_PROVIDER;
  const location = process.env.MODORA_AVAILABILITY_TEST_LOCATION;
  const room = process.env.MODORA_ORG_ROOM;
  const date = process.env.MODORA_AVAILABILITY_TEST_DATE;
  const slotJson = process.env.MODORA_AVAILABILITY_TEST_SLOT;
  if (
    !email ||
    !password ||
    !customer ||
    !service ||
    !provider ||
    !location ||
    !room ||
    !date ||
    !slotJson
  )
    throw new Error("Missing disposable organization scheduling fixture");
  const slot = JSON.parse(slotJson) as { starts_at: string };
  const times = await page.evaluate((value) => {
    function local(ms: number) {
      const d = new Date(ms);
      const shifted = new Date(ms - d.getTimezoneOffset() * 60000);
      return shifted.toISOString().slice(0, 16);
    }
    const start = Date.parse(value);
    return {
      start: local(start),
      transfer: local(start + 30 * 60000),
      end: local(start + 90 * 60000),
    };
  }, slot.starts_at);
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/account/workspace");
  await page.getByText("Organization scheduling", { exact: true }).click();
  const panel = page.getByRole("region", { name: "Organization scheduling" });
  await expect(panel).toBeVisible();
  const rooms = panel
    .getByRole("heading", { name: "Room occupancy" })
    .locator("..");
  await rooms.getByLabel("Location ID").fill(location);
  await rooms.getByLabel("Start date").fill(date);
  await rooms.getByLabel("End date").fill(date);
  const roomResponse = page.waitForResponse(
    (r) =>
      r.url().includes("/v1/room_coordination?") &&
      r.request().method() === "GET",
  );
  await rooms.getByRole("button", { name: "Show schedule" }).click();
  expect((await roomResponse).status()).toBe(200);
  await expect(rooms.getByText("Test Room", { exact: false })).toBeVisible();
  const waiting = panel
    .getByRole("heading", { name: "Appointment waitlist" })
    .locator("..");
  await waiting.getByLabel("Customer ID").fill(customer);
  await waiting.getByLabel("Service ID").fill(service);
  await waiting.getByLabel("Location ID").fill(location);
  await waiting.getByLabel("Preferred start").fill(times.start);
  await waiting.getByLabel("Preferred end").fill(times.end);
  const created = page.waitForResponse(
    (r) =>
      r.url().endsWith("/v1/appointment_waitlist") &&
      r.request().method() === "POST",
  );
  await waiting.getByRole("button", { name: "Add to waitlist" }).click();
  expect((await created).status()).toBe(201);
  await waiting.getByRole("button", { name: "Promote" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Provider ID").fill(provider);
  await dialog.getByLabel("Start time").fill(times.start);
  await dialog.getByLabel("Resource IDs").fill(room);
  const promoted = page.waitForResponse(
    (r) => r.url().endsWith("/promote") && r.request().method() === "POST",
  );
  await dialog.getByRole("button", { name: "Confirm" }).click();
  const promotion = await promoted;
  expect(promotion.status()).toBe(200);
  const data = (await promotion.json()) as { appointment: { id: string } };
  const transfer = panel
    .getByRole("heading", { name: "Transfer appointment" })
    .locator("..");
  await transfer.getByLabel("Appointment ID").fill(data.appointment.id);
  await transfer.getByLabel("Provider ID").fill(provider);
  await transfer.getByLabel("Location ID").fill(location);
  await transfer.getByLabel("Start time").fill(times.transfer);
  await transfer.getByLabel("Resource IDs").fill(room);
  const transferred = page.waitForResponse(
    (r) => r.url().endsWith("/transfer") && r.request().method() === "POST",
  );
  await transfer.getByRole("button", { name: "Transfer", exact: true }).click();
  expect((await transferred).status()).toBe(200);
  const workspace = process.env.MODORA_SCHEDULE_TEST_WORKSPACE;
  if (!workspace) throw new Error("Missing disposable workspace");
  const cleanupStatus = await page.evaluate(
    async ({ appointmentId, workspaceId }) => {
      const csrfResponse = await fetch("/v1/identity/sessions/csrf", {
        credentials: "same-origin",
      });
      const { csrf_token: csrf } = (await csrfResponse.json()) as {
        csrf_token: string;
      };
      const response = await fetch(`/v1/appointments/${appointmentId}/cancel`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Modora-Workspace": workspaceId, "X-CSRFToken": csrf },
      });
      return response.status;
    },
    { appointmentId: data.appointment.id, workspaceId: workspace },
  );
  expect(cleanupStatus).toBe(200);
});
