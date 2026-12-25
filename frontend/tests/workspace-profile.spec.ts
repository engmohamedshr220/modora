import { expect, test, type Page } from "@playwright/test";

const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

const session = {
  account: { email: "person@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

type ProfileState = {
  id: string;
  workspace_id: string;
  slug: string;
  display_name: { ar?: string; en?: string };
  headline: { ar?: string; en?: string };
  bio: { ar?: string; en?: string };
  status: "draft" | "published";
  published_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

async function setupFixture(page: Page, initialProfile: ProfileState | null) {
  let profile = initialProfile ? { ...initialProfile } : null;
  let nextBehavior: "validation" | "conflict" | null = null;
  const patches: {
    body: unknown;
    ifMatch: string | undefined;
    scope: string | undefined;
  }[] = [];

  await page.route("**/v1/identity/sessions/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({
      json: path.endsWith("/csrf") ? { csrf_token: "synthetic" } : session,
    });
  });

  await page.route("**/v1/workspaces/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/owned")) {
      await route.fulfill({ json: { workspace } });
      return;
    }
    await route.fulfill({
      json: workspace,
      headers: { ETag: `"workspace-v1:${workspace.id}:2026-12-23T10:00:00Z"` },
    });
  });

  await page.route("**/v1/api_credentials**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_endpoints**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_deliveries**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });

  await page.route("**/v1/profile", async (route) => {
    if (route.request().method() === "GET") {
      if (!profile) {
        await route.fulfill({
          status: 404,
          json: { code: "not_found" },
        });
        return;
      }
      await route.fulfill({
        json: profile,
        headers: { ETag: `"v${profile.version}"` },
      });
      return;
    }

    const body = route.request().postDataJSON() as {
      slug: string;
      display_name: { ar?: string; en?: string };
      headline?: { ar?: string; en?: string };
      bio?: { ar?: string; en?: string };
    };
    const ifMatch = route.request().headers()["if-match"];
    const scope = route.request().headers()["modora-workspace"];
    patches.push({ body, ifMatch, scope });

    const behavior = nextBehavior;
    nextBehavior = null;

    if (behavior === "validation") {
      await route.fulfill({
        status: 400,
        json: {
          code: "validation_error",
          errors: [{ field: "slug", message: "Reserved slug." }],
        },
      });
      return;
    }

    if (behavior === "conflict") {
      await route.fulfill({
        status: 409,
        json: { code: "conflict" },
      });
      return;
    }

    if (profile && ifMatch !== `"v${profile.version}"`) {
      await route.fulfill({
        status: 412,
        json: { code: "precondition_failed" },
      });
      return;
    }

    const nextVersion = profile ? profile.version + 1 : 1;
    profile = {
      id: profile?.id ?? "p-1",
      workspace_id: workspace.id,
      slug: body.slug,
      display_name: body.display_name ?? {},
      headline: body.headline ?? {},
      bio: body.bio ?? {},
      status: profile?.status ?? "draft",
      published_at: profile?.published_at ?? null,
      version: nextVersion,
      created_at: profile?.created_at ?? "2026-12-23T12:00:00Z",
      updated_at: "2026-12-23T12:05:00Z",
    };
    await route.fulfill({
      json: profile,
      headers: { ETag: `"v${profile.version}"` },
    });
  });

  return {
    patches,
    next: (value: typeof nextBehavior) => {
      nextBehavior = value;
    },
    externalUpdate: (updates: Partial<ProfileState>) => {
      if (!profile) return;
      profile = {
        ...profile,
        ...updates,
        version: profile.version + 1,
      };
    },
  };
}

async function expectNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => {
    const doc = document.documentElement;
    return doc.scrollWidth > doc.clientWidth;
  });
  expect(overflow).toBe(false);
}

test.describe("workspace professional profile", () => {
  test("creates draft, reloads, updates, and handles validation, 409 conflict, and 412 stale ETag in EN at 1280px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page, null);

    await page.goto("/account/workspace");
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");

    const section = page.getByRole("region", { name: "Professional profile" });
    await expect(section).toBeVisible();
    await expect(section.getByText("Draft")).toBeVisible();

    // Client-side validation error on empty form
    await section.getByRole("button", { name: "Save profile" }).click();
    await expect(
      section.getByText("Please fix the highlighted profile fields."),
    ).toBeVisible();
    await expect(section.getByLabel("Public slug")).toHaveAttribute(
      "aria-invalid",
      "true",
    );

    // Create initial draft
    await section.getByLabel("Public slug").fill("cairo-clinic");
    await section.getByLabel("Display name (English)").fill("Cairo Clinic");
    await section.getByLabel("Display name (Arabic)").fill("عيادة القاهرة");
    await section.getByLabel("Headline (English)").fill("Dental & Care");
    await section.getByLabel("Bio (English)").fill("Trusted family care.");
    await section.getByRole("button", { name: "Save profile" }).click();

    await expect(section.getByText("Profile saved.")).toBeVisible();
    expect(api.patches).toHaveLength(1);
    expect(api.patches[0].ifMatch).toBeUndefined();
    expect(api.patches[0].scope).toBe(workspace.id);

    // Reload page and verify persisted profile is read with ETag
    await page.reload();
    const reloadedSection = page.getByRole("region", {
      name: "Professional profile",
    });
    await expect(reloadedSection.getByLabel("Public slug")).toHaveValue(
      "cairo-clinic",
    );
    await expect(
      reloadedSection.getByLabel("Display name (English)"),
    ).toHaveValue("Cairo Clinic");
    await expect(
      reloadedSection.getByLabel("Display name (Arabic)"),
    ).toHaveValue("عيادة القاهرة");

    // Update existing profile (sends If-Match: "v1") and clear optional bio
    await reloadedSection
      .getByLabel("Headline (English)")
      .fill("Modern Dental");
    await reloadedSection.getByLabel("Bio (English)").fill("");
    await reloadedSection.getByRole("button", { name: "Save profile" }).click();
    await expect(reloadedSection.getByText("Profile saved.")).toBeVisible();
    expect(api.patches[1].ifMatch).toBe('"v1"');
    expect((api.patches[1].body as { bio?: unknown }).bio).toEqual({});

    // Backend 400 validation_error
    api.next("validation");
    await reloadedSection.getByLabel("Public slug").fill("reserved-name");
    await reloadedSection.getByRole("button", { name: "Save profile" }).click();
    await expect(reloadedSection.getByText("Reserved slug.")).toBeVisible();

    // Backend 409 slug conflict
    api.next("conflict");
    await reloadedSection.getByLabel("Public slug").fill("taken-slug");
    await reloadedSection.getByRole("button", { name: "Save profile" }).click();
    await expect(
      reloadedSection
        .getByText("This slug is already in use. Choose another slug.")
        .first(),
    ).toBeVisible();

    // Backend 412 stale ETag conflict and Reload recovery
    api.externalUpdate({
      headline: { en: "Updated Externally" },
    });
    await reloadedSection.getByLabel("Public slug").fill("cairo-clinic");
    await reloadedSection
      .getByLabel("Headline (English)")
      .fill("My Local Edit");
    await reloadedSection.getByRole("button", { name: "Save profile" }).click();
    await expect(
      reloadedSection.getByText(
        "This profile was updated elsewhere. Reload the latest version before saving.",
      ),
    ).toBeVisible();

    await reloadedSection
      .getByRole("button", { name: "Reload profile" })
      .click();
    await expect(reloadedSection.getByLabel("Headline (English)")).toHaveValue(
      "Updated Externally",
    );

    await expectNoHorizontalOverflow(page);
  });

  test("renders Arabic RTL layout at 320px and 1280px with zero horizontal overflow", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      localStorage.setItem("modora.locale", "ar");
    });
    await setupFixture(page, {
      id: "p-1",
      workspace_id: workspace.id,
      slug: "nile-care",
      display_name: { ar: "مركز النيل", en: "Nile Care" },
      headline: { ar: "رعاية صحية متكاملة", en: "Integrated Care" },
      bio: { ar: "نبذة عن المركز.", en: "About the center." },
      status: "published",
      published_at: "2026-12-23T11:00:00Z",
      version: 3,
      created_at: "2026-12-23T10:00:00Z",
      updated_at: "2026-12-23T11:00:00Z",
    });

    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/account/workspace");
      await expect(page.locator("html")).toHaveAttribute("lang", "ar");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

      const section = page.getByRole("region", { name: "الملف المهني" });
      await expect(section).toBeVisible();
      await expect(section.getByText("منشور")).toBeVisible();
      await expect(section.getByLabel("المعرّف العام (Slug)")).toHaveAttribute(
        "dir",
        "ltr",
      );
      await expect(
        section.getByLabel("الاسم المعروض (بالعربية)"),
      ).toHaveAttribute("dir", "rtl");

      await expectNoHorizontalOverflow(page);
    }

    // Also verify EN at 320px has zero horizontal overflow
    await page.getByRole("button", { name: "English" }).click();
    await page.setViewportSize({ width: 320, height: 800 });
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
    await expect(
      page.getByRole("region", { name: "Professional profile" }),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });
});
