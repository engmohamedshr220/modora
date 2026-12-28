import { expect, test } from "@playwright/test";

function fixture(name: string): string {
  const value = process.env[name];
  if (!value) throw new Error(`Missing follow-up fixture ${name}`);
  return value;
}

test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");

test("converts a lead, hands off and completes a deal follow-up through the live API", async ({
  browser,
  page,
}) => {
  const workspace = fixture("MODORA_LEAD_TEST_WORKSPACE");
  const otherWorkspace = fixture("MODORA_LEAD_TEST_OTHER_WORKSPACE");
  const leadId = fixture("MODORA_FOLLOW_UP_TEST_LEAD");
  const assigneeId = fixture("MODORA_LEAD_TEST_ASSIGNEE");
  const providerId = fixture("MODORA_FOLLOW_UP_TEST_PROVIDER");

  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(fixture("MODORA_LEAD_TEST_EMAIL"));
  await page
    .getByLabel("Password", { exact: true })
    .fill(fixture("MODORA_LEAD_TEST_PASSWORD"));
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/account/workspace");

  const leads = page.getByRole("region", { name: "Leads" });
  const lead = leads
    .getByRole("listitem")
    .filter({ hasText: "Synthetic follow-up contact" });
  await expect(lead).toBeVisible({ timeout: 15_000 });
  await lead.getByRole("button", { name: "Open", exact: true }).click();
  await leads.getByLabel("Deal title").fill("Synthetic follow-up opportunity");
  const conversion = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/leads/${leadId}/deal` &&
      response.request().method() === "POST",
  );
  await leads.getByRole("button", { name: "Create deal", exact: true }).click();
  const converted = await conversion;
  expect(converted.status()).toBe(201);
  const dealId = (await converted.json()).id as string;
  await leads.getByRole("button", { name: "Open related deal" }).click();

  const deals = page.getByRole("region", { name: "Deals" });
  const card = deals
    .locator(".workspace-deals-card")
    .filter({ hasText: "Synthetic follow-up opportunity" });
  await expect(card).toBeVisible({ timeout: 15_000 });
  await card.getByRole("button", { name: "Open deal" }).click();
  const followUps = deals.getByRole("region", { name: "Sales follow-ups" });
  await expect(followUps.getByLabel("Assigned to")).toBeVisible();

  const dueLocal = await page.evaluate(() => {
    const future = new Date(Date.now() + 2 * 24 * 60 * 60 * 1000);
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Africa/Cairo",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).formatToParts(future);
    const values = Object.fromEntries(
      parts.map((part) => [part.type, part.value]),
    );
    return `${values.year}-${values.month}-${values.day}T${values.hour}:${values.minute}`;
  });
  const createdResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/deals/${dealId}/follow_ups` &&
      response.request().method() === "POST",
  );
  await followUps.getByLabel("Action").fill("Review signed proposal");
  await followUps.getByLabel("Assigned to").selectOption(assigneeId);
  await followUps.getByLabel("Due in workspace time").fill(dueLocal);
  await followUps.getByRole("button", { name: "Add follow-up" }).click();
  const created = await createdResponse;
  expect(created.status()).toBe(201);
  expect(created.headers()["content-type"]).toContain("application/json");
  expect(created.request().headers()["idempotency-key"]).toBeTruthy();
  const followUp = (await created.json()) as { id: string; due_at: string };
  expect(followUp.due_at).toMatch(/Z$/);
  await expect(followUps.getByText("Review signed proposal")).toBeVisible();

  const detailsResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/follow_ups/${followUp.id}` &&
      response.request().method() === "GET",
  );
  await followUps
    .getByRole("button", { name: /Review signed proposal/ })
    .click();
  const detail = followUps.getByRole("dialog", { name: "Follow-up details" });
  expect((await detailsResponse).status()).toBe(200);
  await detail.getByLabel("Action").fill("Review proposal with client");
  const assignee = detail.getByLabel("Assigned to");
  await assignee.selectOption(providerId);
  await expect(assignee).toHaveValue(providerId);
  const editResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/follow_ups/${followUp.id}` &&
      response.request().method() === "PATCH",
  );
  await detail.getByRole("button", { name: "Save changes" }).focus();
  await page.keyboard.press("Enter");
  const edited = await editResponse;
  expect(edited.status()).toBe(200);
  expect(edited.request().headers()["if-match"]).toBe('"v1"');
  expect(edited.request().headers()["idempotency-key"]).toBeTruthy();
  expect(edited.request().postDataJSON()).toMatchObject({
    title: "Review proposal with client",
    assignee_membership_id: providerId,
  });
  await expect(
    detail.getByRole("heading", { name: "Review proposal with client" }),
  ).toBeVisible();

  const providerContext = await browser.newContext();
  const providerPage = await providerContext.newPage();
  await providerPage.goto("/sign-in");
  await providerPage
    .getByLabel("Email")
    .fill(fixture("MODORA_LEAD_TEST_PROVIDER_EMAIL"));
  await providerPage
    .getByLabel("Password", { exact: true })
    .fill(fixture("MODORA_LEAD_TEST_PROVIDER_PASSWORD"));
  await providerPage
    .getByRole("button", { name: "Sign in", exact: true })
    .click();
  await expect(providerPage).toHaveURL(/\/account$/);
  await providerPage.goto("/account/workspace");
  const queue = providerPage.getByRole("region", { name: "Sales follow-ups" });
  await expect(queue.getByText("Review proposal with client")).toBeVisible();
  await queue
    .getByRole("button", { name: /Review proposal with client/ })
    .click();
  const providerDetail = queue.getByRole("dialog", {
    name: "Follow-up details",
  });
  await expect(
    providerDetail.getByRole("button", { name: "Complete" }),
  ).toBeVisible();
  const completeResponse = providerPage.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/follow_ups/${followUp.id}` &&
      response.request().method() === "PATCH",
  );
  await providerDetail.getByRole("button", { name: "Complete" }).click();
  const completed = await completeResponse;
  expect(completed.status()).toBe(200);
  await expect(providerDetail.getByText(/Status: Completed/)).toBeVisible();
  await providerDetail.getByRole("button", { name: "Close" }).click();
  await expect(queue.getByText("Review proposal with client")).toHaveCount(0);
  await providerContext.close();

  const isolation = await page.evaluate(
    async ({ otherWorkspace, id }) => {
      const response = await fetch(`/v1/follow_ups/${id}`, {
        headers: { "Modora-Workspace": otherWorkspace },
      });
      return response.status;
    },
    { otherWorkspace, id: followUp.id },
  );
  expect(isolation).toBe(404);

  const history = await page.evaluate(
    async ({ workspace, dealId }) => {
      const response = await fetch(`/v1/deals/${dealId}/activity`, {
        headers: { "Modora-Workspace": workspace },
      });
      return (await response.json()) as {
        results: Array<{ kind: string; follow_up_id?: string; title?: string }>;
      };
    },
    { workspace, dealId },
  );
  const activity = history.results.find(
    (row) =>
      row.follow_up_id === followUp.id && row.kind === "follow_up_completed",
  );
  expect(activity).toBeTruthy();
  expect(activity).not.toHaveProperty("title");
});
