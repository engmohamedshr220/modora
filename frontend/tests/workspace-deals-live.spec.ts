import { expect, test } from "@playwright/test";
import { dealMessages } from "../src/i18n/messages";

function fixture(key: string): string {
  const value = process.env[key];
  if (!value) throw new Error(`Missing deal staging fixture ${key}`);
  return value;
}

test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");

test("converts, moves, and configures a deal against the staging API", async ({
  page,
}) => {
  const leadId = fixture("MODORA_DEAL_TEST_LEAD");
  const workspace = fixture("MODORA_LEAD_TEST_WORKSPACE");
  const otherWorkspace = fixture("MODORA_LEAD_TEST_OTHER_WORKSPACE");
  const otherLead = fixture("MODORA_LEAD_TEST_OTHER_LEAD");

  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(fixture("MODORA_LEAD_TEST_EMAIL"));
  await page
    .getByLabel("Password", { exact: true })
    .fill(fixture("MODORA_LEAD_TEST_PASSWORD"));
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  const planAccess = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/v1/workspace_plan_access" &&
      response.request().method() === "GET",
  );
  const initialDealReads = Promise.all([
    page.waitForResponse(
      (response) => new URL(response.url()).pathname === "/v1/pipeline",
    ),
    page.waitForResponse(
      (response) => new URL(response.url()).pathname === "/v1/deals",
    ),
  ]);
  await page.goto("/account/workspace");
  const [pipelineResponse, dealsResponse] = await initialDealReads;
  expect(pipelineResponse.status(), await pipelineResponse.text()).toBe(200);
  expect(dealsResponse.status(), await dealsResponse.text()).toBe(200);
  expect(pipelineResponse.headers()["content-type"]).toContain(
    "application/json",
  );
  expect(dealsResponse.headers()["content-type"]).toContain("application/json");
  const plan = (await (await planAccess).json()) as {
    modules: Array<{ module_code: string; is_enabled: boolean }>;
  };
  expect(
    plan.modules.some(
      (module) => module.module_code === "crm" && module.is_enabled,
    ),
  ).toBe(true);
  await expect(page.getByRole("region", { name: "Deals" })).toBeVisible();

  const leads = page.getByRole("region", { name: "Leads" });
  const row = leads
    .getByRole("listitem")
    .filter({ hasText: "Synthetic assigned filter lead" });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Open", exact: true }).click();
  await leads.getByLabel("Deal title").fill("Synthetic live opportunity");
  const conversion = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/leads/${leadId}/deal` &&
      response.request().method() === "POST",
  );
  await leads.getByRole("button", { name: "Create deal", exact: true }).focus();
  await page.keyboard.press("Enter");
  const converted = await conversion;
  expect(converted.status()).toBe(201);
  expect(converted.request().headers()["idempotency-key"]).toBeTruthy();
  const receipt = (await converted.json()) as {
    id: string;
    workspace_id: string;
    lead_id: string;
  };
  expect(receipt).toMatchObject({ workspace_id: workspace, lead_id: leadId });
  expect(receipt).not.toHaveProperty("title");

  const dealRead = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/deals/${receipt.id}` &&
      response.request().method() === "GET",
  );
  const activityRead = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/deals/${receipt.id}/activity` &&
      response.request().method() === "GET",
  );
  await leads.getByRole("button", { name: "Open related deal" }).click();
  const [dealReadResponse, activityReadResponse] = await Promise.all([
    dealRead,
    activityRead,
  ]);
  const dealRecord = (await dealReadResponse.json()) as { title: string };
  expect(dealReadResponse.status()).toBe(200);
  expect(activityReadResponse.status()).toBe(200);
  expect(dealReadResponse.headers()["content-type"]).toContain(
    "application/json",
  );
  expect(activityReadResponse.headers()["content-type"]).toContain(
    "application/json",
  );
  expect(dealRecord.title).toBe("Synthetic live opportunity");
  const deals = page.getByRole("region", { name: /^(Deals|الصفقات)$/ });
  await expect(
    deals.getByRole("heading", { name: "Synthetic live opportunity" }),
  ).toBeVisible({ timeout: 15_000 });
  await deals.getByLabel("Move deal").selectOption("proposal");
  const movement = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/deals/${receipt.id}/stage` &&
      response.request().method() === "PATCH",
  );
  await deals.getByRole("button", { name: "Move deal", exact: true }).focus();
  await page.keyboard.press("Enter");
  const moved = await movement;
  expect(moved.status()).toBe(200);
  expect(moved.request().headers()["if-match"]).toBe('"v1"');
  const moveKey = moved.request().headers()["idempotency-key"];
  expect(moveKey).toBeTruthy();
  await expect(deals.getByText("Stage: Proposal")).toBeVisible();
  await expect(
    deals.getByText(/Stage changed: Qualified → Proposal/),
  ).toBeVisible();

  const checks = await page.evaluate(
    async ({ workspace, otherWorkspace, otherLead, dealId, moveKey }) => {
      const csrf = (
        (await (await fetch("/v1/identity/sessions/csrf")).json()) as {
          csrf_token: string;
        }
      ).csrf_token;
      const writeHeaders = {
        "Content-Type": "application/json",
        "Modora-Workspace": workspace,
        "X-CSRFToken": csrf,
        "Idempotency-Key": moveKey,
        "If-Match": '"v1"',
      };
      const replay = await fetch(`/v1/deals/${dealId}/stage`, {
        method: "PATCH",
        headers: writeHeaders,
        body: JSON.stringify({ stage_code: "proposal" }),
      });
      const stale = await fetch(`/v1/deals/${dealId}/stage`, {
        method: "PATCH",
        headers: { ...writeHeaders, "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ stage_code: "negotiation" }),
      });
      const hiddenDeal = await fetch(`/v1/deals/${dealId}`, {
        headers: { "Modora-Workspace": otherWorkspace },
      });
      const hiddenLead = await fetch(`/v1/leads/${otherLead}/deal`, {
        method: "POST",
        headers: { ...writeHeaders, "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({ title: "Hidden" }),
      });
      const history = await fetch(`/v1/deals/${dealId}/activity`, {
        headers: { "Modora-Workspace": workspace },
      });
      return {
        replay: replay.status,
        replayed: replay.headers.get("Idempotent-Replayed"),
        stale: stale.status,
        hiddenDeal: hiddenDeal.status,
        hiddenLead: hiddenLead.status,
        history: await history.json(),
      };
    },
    { workspace, otherWorkspace, otherLead, dealId: receipt.id, moveKey },
  );
  expect(checks).toMatchObject({
    replay: 200,
    replayed: "true",
    stale: 412,
    hiddenDeal: 404,
    hiddenLead: 404,
  });
  expect(
    checks.history.results.map((item: { kind: string }) => item.kind),
  ).toEqual(["stage_changed", "created"]);

  await deals.getByRole("button", { name: "Configure pipeline" }).click();
  const firstStage = deals.locator("fieldset").first();
  await firstStage.getByLabel("English label").fill("Qualified live");
  await firstStage.getByLabel("Arabic label").fill("مرحلة مؤهلة مباشرة");
  await deals
    .locator(".workspace-leads-heading")
    .getByRole("combobox")
    .selectOption("proposal");
  await expect(firstStage.getByLabel("English label")).toHaveValue(
    "Qualified live",
  );
  const update = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/v1/pipeline" &&
      response.request().method() === "PUT",
  );
  await deals.getByRole("button", { name: "Save pipeline" }).focus();
  await page.keyboard.press("Enter");
  const updated = await update;
  expect(updated.status()).toBe(200);
  expect(updated.request().headers()["if-match"]).toBe('"v0"');
  expect(updated.request().headers()["idempotency-key"]).toBeTruthy();
  await deals.getByLabel("Stage").selectOption("");
  await expect(
    deals.getByRole("heading", { name: "Qualified live" }),
  ).toBeVisible();

  await page.reload();
  await expect(
    deals.getByRole("heading", { name: "Qualified live" }),
  ).toBeVisible();
  const card = deals
    .locator(".workspace-deals-card")
    .filter({ hasText: "Synthetic live opportunity" });
  await expect(card).toBeVisible();
  await card.getByRole("button", { name: "Open deal" }).click();
  await expect(deals.getByText("Stage: Proposal")).toBeVisible();
  await expect(
    deals.getByText(/Stage changed: Qualified live → Proposal/),
  ).toBeVisible();

  await deals.getByRole("button", { name: dealMessages.en.configure }).click();
  await deals
    .locator("fieldset")
    .first()
    .getByLabel(dealMessages.en.english)
    .fill("Qualified external");
  const externalPipeline = await page.evaluate(async (workspace) => {
    const csrf = (
      (await (await fetch("/v1/identity/sessions/csrf")).json()) as {
        csrf_token: string;
      }
    ).csrf_token;
    const current = await fetch("/v1/pipeline", {
      headers: { "Modora-Workspace": workspace },
    });
    const pipeline = (await current.json()) as {
      stages: Array<{
        code: string;
        label_en: string;
        label_ar: string;
        kind: string;
        state: string;
        position: number | null;
      }>;
    };
    const qualified = pipeline.stages.find(
      (stage) => stage.code === "qualified",
    );
    if (!qualified) throw new Error("Missing qualified pipeline stage");
    qualified.label_en = "Qualified external";
    const updated = await fetch("/v1/pipeline", {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        "Modora-Workspace": workspace,
        "X-CSRFToken": csrf,
        "If-Match": '"v1"',
        "Idempotency-Key": crypto.randomUUID(),
      },
      body: JSON.stringify({
        stages: pipeline.stages
          .filter(({ kind }) => kind === "open")
          .map(({ code, label_en, label_ar, state, position }) => ({
            code,
            label_en,
            label_ar,
            state,
            position,
          })),
      }),
    });
    return { status: updated.status };
  }, workspace);
  expect(externalPipeline.status).toBe(200);
  await deals.getByRole("button", { name: dealMessages.en.save }).click();
  await expect(deals.getByRole("alert")).toContainText(dealMessages.en.stale);
  await deals.getByRole("button", { name: dealMessages.en.reload }).click();
  await expect(
    deals.getByRole("heading", { name: "Qualified external" }),
  ).toBeVisible();

  for (const { locale, direction, width } of [
    { locale: "العربية", direction: "rtl", width: 320 },
    { locale: "English", direction: "ltr", width: 1280 },
  ]) {
    await page.setViewportSize({ width, height: 900 });
    await page.getByRole("button", { name: locale, exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("dir", direction);
    if (locale === "العربية") {
      await expect(
        deals.getByRole("heading", { name: "مرحلة مؤهلة مباشرة" }),
      ).toBeVisible();
      const liveDeal = deals
        .locator(".workspace-deals-card")
        .filter({ hasText: "Synthetic live opportunity" });
      await liveDeal
        .getByRole("button", { name: dealMessages.ar.open })
        .click();
      await deals.getByLabel(dealMessages.ar.move).selectOption("negotiation");
      const arabicMove = page.waitForResponse(
        (response) =>
          new URL(response.url()).pathname ===
            `/v1/deals/${receipt.id}/stage` &&
          response.request().method() === "PATCH",
      );
      await deals.getByRole("button", { name: dealMessages.ar.move }).click();
      expect((await arabicMove).status()).toBe(200);
      await expect(
        deals.getByText(`${dealMessages.ar.stage}: تفاوض`),
      ).toBeVisible();
    }
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBe(width);
  }
});
