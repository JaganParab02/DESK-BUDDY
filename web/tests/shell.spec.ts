import { test, expect, type Page } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
test("a signed-in tab expires at the token deadline", async ({
  page,
  request,
}) => {
  await page.clock.install();
  await page.goto("/login");
  expect(
    (
      await request.post("/api/auth/register", {
        data: {
          username: "Deadline",
          email: "deadline@example.com",
          password: pass,
        },
      })
    ).status(),
  ).toBe(201);
  await signIn(page, "Deadline");
  await page.clock.fastForward("01:00:01");
  await expect(
    page.getByText("Your session expired. Sign in again."),
  ).toBeVisible();
  await expect(page).toHaveURL(/\/login$/);
});
test("registration controls follow a closed policy", async ({ page }) => {
  await page.route("**/api/auth/policy", (r) =>
    r.fulfill({ json: { registration_open: false } }),
  );
  await page.goto("/register");
  await expect(
    page.getByRole("heading", { name: "Registration unavailable" }),
  ).toBeVisible();
  await expect(page.getByLabel("Password")).toHaveCount(0);
  await page.getByRole("link", { name: "Return to sign in" }).click();
  await expect(
    page.getByRole("link", { name: "Create an account" }),
  ).toHaveCount(0);
});
const pass = "synthetic-test-pass";
async function signIn(page: Page, name: string) {
  await page.getByLabel("Username or email").fill(name);
  await page.getByLabel("Password", { exact: true }).fill(pass);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome, " + name + "." }),
  ).toBeVisible();
  await expect(
    page.getByText("Connected", { exact: true }).first(),
  ).toBeVisible();
}
async function accessible(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
    .analyze();
  expect(
    violations.map((v) => ({
      rule: v.id,
      targets: v.nodes.map((n) => n.target),
    })),
  ).toEqual([]);
}
async function capture(page: Page, name: string) {
  if (process.env.E2E_CAPTURE)
    await page.screenshot({
      path: "../docs/v4.1/" + name + ".png",
      animations: "disabled",
    });
}
test("protected routing, registration, live home, sign-out and account isolation", async ({
  page,
  request,
}) => {
  await page.goto("/devices");
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByText("Create an account")).toBeVisible();
  await capture(page, "sign-in");
  await accessible(page);
  await page.getByText("Create an account").click();
  await page.getByLabel("Username", { exact: true }).fill("Demo");
  await page.getByLabel("Email", { exact: true }).fill("demo@example.com");
  await page.getByLabel("Password", { exact: true }).fill(pass);
  await page.getByRole("button", { name: "Create account" }).click();
  await signIn(page, "Demo");
  await capture(page, "home");
  await accessible(page);
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([
    "deskbuddy-appearance",
  ]);
  expect(await page.evaluate(() => sessionStorage.length)).toBe(0);
  await page.getByRole("button", { name: "Collapse navigation" }).click();
  await page.getByRole("link", { name: "Devices", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Devices is planned" }),
  ).toBeVisible();
  await page.locator("summary").focus();
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  if (
    !(await page
      .getByRole("button", { name: "Sign out", exact: true })
      .isVisible())
  )
    await page.locator("summary").click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await page.getByRole("button", { name: "Sign out everywhere" }).click();
  await expect(page.getByText("Signed out on all devices.")).toBeVisible();
  expect(
    (
      await request.post("/api/auth/register", {
        data: {
          username: "Second",
          email: "second@example.com",
          password: pass,
        },
      })
    ).status(),
  ).toBe(201);
  await signIn(page, "Second");
  await expect(page.getByText("Demo", { exact: true })).toHaveCount(0);
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await capture(page, "mobile");
  await page
    .getByRole("dialog")
    .getByRole("link", { name: "Memory", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Memory is planned" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await page.reload();
  await expect(page).toHaveURL(/\/login$/);
});
test("failed credentials, readiness failure, light theme and server-revoked session", async ({
  page,
  request,
}) => {
  await page.goto("/login");
  await page.getByLabel("Appearance").selectOption("Light");
  await accessible(page);
  await page.getByLabel("Username or email").fill("Missing");
  await page.getByLabel("Password").fill(pass);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("credentials");
  expect(
    (
      await request.post("/api/auth/register", {
        data: {
          username: "Expiry",
          email: "expiry@example.com",
          password: pass,
        },
      })
    ).status(),
  ).toBe(201);
  await signIn(page, "Expiry");
  await accessible(page);
  await page.route("**/api/health/ready", (r) =>
    r.fulfill({ status: 503, body: "{}" }),
  );
  await page.getByRole("button", { name: "Check connection" }).click();
  await expect(
    page.getByText("Unavailable", { exact: true }).first(),
  ).toBeVisible();
  await page.unroute("**/api/health/ready");
  const token = await (
    await request.post("/api/auth/login", {
      form: { username: "Expiry", password: pass },
    })
  ).json();
  expect(
    (
      await request.post("/api/auth/logout", {
        headers: { Authorization: "Bearer " + token.access_token },
      })
    ).status(),
  ).toBe(204);
  await page.getByRole("button", { name: "Check connection" }).click();
  await expect(
    page.getByText("Your session expired. Sign in again."),
  ).toBeVisible();
  await expect(page.locator("aside")).toHaveCount(0);
});
