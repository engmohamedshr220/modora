import { defineConfig, devices } from "@playwright/test";

const stagingOrigin = process.env.MODORA_STAGING_ORIGIN;
const stagingUser = process.env.MODORA_REVIEWER_USER;
const stagingPassword = process.env.MODORA_REVIEWER_PASSWORD;

if (
  stagingOrigin &&
  (!/^http:\/\/127\.0\.0\.1:[0-9]+$/.test(stagingOrigin) ||
    !stagingUser ||
    !stagingPassword)
) {
  throw new Error(
    "Staging requires a loopback origin and reviewer credentials.",
  );
}

export default defineConfig({
  testDir: "./tests",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  reporter: "list",
  use: {
    baseURL: stagingOrigin ?? "http://127.0.0.1:4174",
    ...(stagingOrigin
      ? {
          httpCredentials: {
            origin: stagingOrigin,
            username: stagingUser!,
            password: stagingPassword!,
          },
          trace: "off",
          screenshot: "off",
          video: "off",
        }
      : {}),
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: stagingOrigin
    ? undefined
    : {
        command: "npm run preview -- --port 4174",
        url: "http://127.0.0.1:4174",
        reuseExistingServer: false,
        timeout: 30_000,
      },
});
