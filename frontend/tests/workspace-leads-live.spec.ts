import { expect, test } from "@playwright/test";
import { leadMessages } from "../src/i18n/messages";

function fixture(key: string): string {
  const value = process.env[key];
  if (!value) throw new Error(`Missing lead staging fixture ${key}`);
  return value;
}

test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");

test("captures, assigns, edits and scopes a lead through the staging API", async ({
  page,
  browser,
}) => {
  test.setTimeout(120_000);
  const email = fixture("MODORA_LEAD_TEST_EMAIL");
  const password = fixture("MODORA_LEAD_TEST_PASSWORD");
  const branchId = fixture("MODORA_LEAD_TEST_BRANCH");
  const assigneeId = fixture("MODORA_LEAD_TEST_ASSIGNEE");
  const providerEmail = fixture("MODORA_LEAD_TEST_PROVIDER_EMAIL");
  const providerPassword = fixture("MODORA_LEAD_TEST_PROVIDER_PASSWORD");
  const otherWorkspaceId = fixture("MODORA_LEAD_TEST_OTHER_WORKSPACE");
  const otherLeadName = "Other workspace synthetic lead";

  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/account/workspace");

  const panel = page.getByRole("region", { name: "Leads" });
  await panel.scrollIntoViewIfNeeded();
  await expect(panel.getByRole("heading", { name: "Leads" })).toBeVisible();
  const createForm = panel.locator("form").first();
  const fullName = "Synthetic live lead";
  const leadEmail = "live-lead@example.invalid";

  await createForm.getByLabel("Full name", { exact: true }).fill(fullName);
  const invalidRequest = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/v1/leads" &&
      response.request().method() === "POST",
  );
  await createForm
    .getByRole("button", { name: "Add lead", exact: true })
    .click();
  expect((await invalidRequest).status()).toBe(400);
  await expect(createForm.getByRole("alert")).toContainText(
    "Check the lead details and try again.",
  );

  await createForm.getByLabel("Email").fill(leadEmail);
  await createForm.getByLabel("Branch").selectOption(branchId);
  const assignee = createForm.getByLabel("Assignee");
  await expect(assignee.locator(`option[value="${assigneeId}"]`)).toHaveCount(
    1,
  );
  await assignee.selectOption(assigneeId);

  const createdRequest = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/v1/leads" &&
      response.request().method() === "POST",
  );
  const createButton = createForm.getByRole("button", {
    name: "Add lead",
    exact: true,
  });
  await createButton.focus();
  await page.keyboard.press("Enter");
  const createdResponse = await createdRequest;
  expect(createdResponse.status()).toBe(201);
  const receipt = (await createdResponse.json()) as {
    id: string;
    workspace_id: string;
  };
  expect(receipt.workspace_id).toBe(fixture("MODORA_LEAD_TEST_WORKSPACE"));
  expect(receipt).not.toHaveProperty("email");
  expect(receipt).not.toHaveProperty("full_name");

  const detail = panel.locator(".workspace-leads-detail");
  const assigneeFilter = panel.getByLabel("Assignee").first();
  await expect(
    assigneeFilter.locator(`option[value="${assigneeId}"]`),
  ).toHaveCount(1);
  const filteredRequest = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return (
      url.pathname === "/v1/leads" &&
      response.request().method() === "GET" &&
      url.searchParams.get("assignee_membership_id") === assigneeId
    );
  });
  await assigneeFilter.selectOption(assigneeId);
  await filteredRequest;
  await assigneeFilter.selectOption("all");
  await expect(detail.getByRole("heading", { name: fullName })).toBeVisible();
  const editForm = detail.locator("form");
  const editAssignee = editForm.getByLabel("Assignee", { exact: true });
  await editAssignee.selectOption("");
  await expect(editAssignee).toHaveValue("");
  await editForm
    .getByLabel("Full name", { exact: true })
    .fill(`${fullName} edited`);
  await expect(editForm.getByLabel("Full name", { exact: true })).toHaveValue(
    `${fullName} edited`,
  );
  const updateRequest = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/leads/${receipt.id}` &&
      response.request().method() === "PATCH",
  );
  const saveButton = editForm.getByRole("button", {
    name: "Save changes",
    exact: true,
  });
  await saveButton.focus();
  await expect(saveButton).toBeFocused();
  await saveButton.click();
  const updateResponse = await updateRequest;
  expect(updateResponse.status()).toBe(200);
  expect(updateResponse.request().postDataJSON()).toMatchObject({
    full_name: `${fullName} edited`,
    assignee_membership_id: null,
  });
  const updated = (await updateResponse.json()) as {
    full_name: string;
    assignee_membership_id: string | null;
  };
  expect(updated).toMatchObject({
    full_name: `${fullName} edited`,
    assignee_membership_id: null,
  });
  const hiddenWorkspace = await page.evaluate(async (workspaceId) => {
    const response = await fetch("/v1/leads", {
      headers: { "Modora-Workspace": workspaceId },
      credentials: "same-origin",
    });
    const body = (await response.json()) as {
      code?: string;
      results?: unknown[];
    };
    return { status: response.status, code: body.code, results: body.results };
  }, otherWorkspaceId);
  expect(hiddenWorkspace).toMatchObject({ status: 404, code: "not_found" });
  expect(hiddenWorkspace.results).toBeUndefined();
  await expect(panel.getByText(otherLeadName, { exact: true })).toHaveCount(0);

  const externalUpdate = await page.evaluate(
    async ({ id, workspaceId }) => {
      const csrfResponse = await fetch("/v1/identity/sessions/csrf", {
        credentials: "same-origin",
      });
      const { csrf_token: csrf } = (await csrfResponse.json()) as {
        csrf_token: string;
      };
      const detailResponse = await fetch(`/v1/leads/${id}`, {
        headers: { "Modora-Workspace": workspaceId },
        credentials: "same-origin",
      });
      const etag = detailResponse.headers.get("ETag");
      if (!etag) throw new Error("Missing lead revision tag");
      const updateResponse = await fetch(`/v1/leads/${id}`, {
        method: "PATCH",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "Modora-Workspace": workspaceId,
          "X-CSRFToken": csrf,
          "If-Match": etag,
        },
        body: JSON.stringify({ notes: "External synthetic correction" }),
      });
      return updateResponse.status;
    },
    { id: receipt.id, workspaceId: receipt.workspace_id },
  );
  expect(externalUpdate).toBe(200);

  await editForm
    .getByLabel("Notes", { exact: true })
    .fill("Stale browser correction");
  const staleRequest = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/leads/${receipt.id}` &&
      response.request().method() === "PATCH",
  );
  await saveButton.click();
  expect((await staleRequest).status()).toBe(412);
  await expect(detail.getByRole("alert")).toContainText(
    "This lead changed elsewhere. Reload it before saving.",
  );
  await detail
    .getByRole("button", { name: "Reload lead", exact: true })
    .click();
  await expect(editForm.getByLabel("Full name", { exact: true })).toBeFocused();
  const notes = editForm.locator("textarea");
  await expect(notes).toHaveValue("External synthetic correction");
  await notes.fill("Final synthetic correction");
  const recoveredRequest = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/leads/${receipt.id}` &&
      response.request().method() === "PATCH",
  );
  await editForm
    .getByRole("button", { name: "Save changes", exact: true })
    .click();
  expect((await recoveredRequest).status()).toBe(200);

  const providerContext = await browser.newContext();
  try {
    const providerPage = await providerContext.newPage();
    await providerPage.goto("/sign-in");
    await providerPage.getByLabel("Email").fill(providerEmail);
    await providerPage
      .getByLabel("Password", { exact: true })
      .fill(providerPassword);
    await providerPage
      .getByRole("button", { name: "Sign in", exact: true })
      .click();
    await expect(providerPage).toHaveURL(/\/account$/);
    await providerPage.goto("/account/workspace");
    const providerPanel = providerPage.locator(".workspace-leads");
    await expect(
      providerPanel.getByRole("heading", { name: "Leads" }),
    ).toBeVisible();
    const providerAssigneeFilter = providerPanel
      .locator(".workspace-leads-filters select")
      .nth(1);
    await expect(providerAssigneeFilter).toBeVisible();
    await expect(
      providerAssigneeFilter.locator('option[value="unassigned"]'),
    ).toHaveCount(1);
    await expect(
      providerAssigneeFilter.locator(`option[value="${assigneeId}"]`),
    ).toHaveCount(1);
    await expect(providerAssigneeFilter).not.toContainText(
      "crm-assignee@example.invalid",
    );
    await providerPanel
      .getByRole("button", { name: "Open", exact: true })
      .first()
      .click();
    const denial = await providerPage.evaluate(
      async ({ id, workspaceId }) => {
        const csrfResponse = await fetch("/v1/identity/sessions/csrf", {
          credentials: "same-origin",
        });
        const { csrf_token: csrf } = (await csrfResponse.json()) as {
          csrf_token: string;
        };
        const detailResponse = await fetch(`/v1/leads/${id}`, {
          headers: { "Modora-Workspace": workspaceId },
          credentials: "same-origin",
        });
        const etag = detailResponse.headers.get("ETag");
        if (!etag) throw new Error("Missing provider lead revision tag");
        const response = await fetch(`/v1/leads/${id}`, {
          method: "PATCH",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "Modora-Workspace": workspaceId,
            "X-CSRFToken": csrf,
            "If-Match": etag,
          },
          body: JSON.stringify({ notes: "Provider write must be denied" }),
        });
        return { status: response.status, body: await response.json() };
      },
      { id: receipt.id, workspaceId: receipt.workspace_id },
    );
    expect(denial).toMatchObject({
      status: 403,
      body: { code: "permission_denied" },
    });
  } finally {
    await providerContext.close();
  }

  for (const { locale, direction, width } of [
    { locale: "English", direction: "ltr", width: 1280 },
    { locale: "العربية", direction: "rtl", width: 320 },
    { locale: "العربية", direction: "rtl", width: 1280 },
    { locale: "English", direction: "ltr", width: 320 },
  ]) {
    await page.setViewportSize({ width, height: 900 });
    await page.getByRole("button", { name: locale, exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("dir", direction);
    const messageLocale = locale === "English" ? "en" : "ar";
    await expect(
      page.getByRole("region", {
        name: leadMessages[messageLocale].heading,
      }),
    ).toBeVisible();
    const documentWidth = await page.evaluate(
      () => document.documentElement.scrollWidth,
    );
    expect(
      documentWidth,
      `${locale} at ${width}px overflows horizontally`,
    ).toBe(width);
  }
});
