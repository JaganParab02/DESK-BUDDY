import { test, expect, type Page } from "@playwright/test";
import { spawn } from "node:child_process";
import { once } from "node:events";
import AxeBuilder from "@axe-core/playwright";
const pass = "synthetic-workspace-pass";
async function nav(page: Page, name: string) {
  await page
    .getByRole("navigation", { name: "Workspace" })
    .getByRole("link", { name, exact: true })
    .click();
}
async function shot(page: Page, name: string) {
  if (process.env.V42_CAPTURE)
    await page.screenshot({
      path: "../docs/v4.2/" + name + ".png",
      fullPage: name === "dashboard",
      animations: "disabled",
    });
}
test("account workspace from enrollment to reviewed action, memory and schedules", async ({
  page,
  request,
}) => {
  test.setTimeout(100000);
  expect(
    (
      await request.post("/api/auth/register", {
        data: {
          username: "Workspace",
          email: "workspace@example.com",
          password: pass,
        },
      })
    ).status(),
  ).toBe(201);
  await page.goto("/login");
  await page.getByLabel("Username or email").fill("Workspace");
  await page.getByLabel("Password", { exact: true }).fill(pass);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText("No workflows recorded.")).toBeVisible();
  await shot(page, "dashboard");
  await nav(page, "Devices");
  await page.getByLabel("Device name").fill("Review PC");
  await page.getByRole("button", { name: "Enroll device" }).click();
  const dialog = page.getByRole("dialog");
  const id = await dialog.locator("dd").first().innerText(),
    token = await dialog.locator("dd code").innerText();
  const agent = spawn(
    process.env.PYTHON || "python",
    ["tests/simulated_agent.py"],
    { stdio: ["pipe", "pipe", "ignore"], windowsHide: true },
  );
  try {
    const connected = once(agent.stdout, "data");
    agent.stdin.end(JSON.stringify([id, token]) + "\n");
    await connected;
    await dialog.getByRole("button", { name: "Done" }).click();
    await page.getByRole("button", { name: "Refresh devices" }).click();
    await expect(
      page.getByRole("button", { name: "Review action" }),
    ).toBeEnabled();
    await shot(page, "devices");
    await nav(page, "Assistant");
    await page.getByLabel("Target device").selectOption(id);
    const send = async (text: string) => {
      await page.getByLabel("Message", { exact: true }).fill(text);
      await page.getByRole("button", { name: "Send message" }).click();
    };
    await send("check system status");
    await page.getByRole("button", { name: "Review proposed plan" }).click();
    await expect(
      dialog.getByText("Get system status", { exact: true }),
    ).toBeVisible();
    await shot(page, "review");
    await dialog
      .getByRole("button", { name: "Confirm plan submission" })
      .click();
    await expect(page.getByText("Workflow: succeeded")).toBeVisible();
    await send("how much ram is available?");
    await expect(
      page.getByText("The confirmed status reported 2.5 GB available."),
    ).toBeVisible();
    await page.getByRole("link", { name: /View workflow/ }).click();
    await expect(
      page.getByRole("heading", { name: "Step timeline" }),
    ).toBeVisible();
    await expect(
      page.getByRole("listitem").filter({ hasText: "get system status" }),
    ).toBeVisible();
    await nav(page, "Assistant");
    await page
      .getByRole("button", { name: "New conversation", exact: true })
      .first()
      .click();
    await send("Hello");
    await expect(page.getByText("Synthetic provider reply.")).toBeVisible();
    await expect(
      page.getByText("The confirmed status reported 2.5 GB available."),
    ).toHaveCount(0);
    await nav(page, "Memory");
    await page.getByLabel("Enable persistent memory").check();
    await page.getByRole("button", { name: "Save memory policy" }).click();
    await page.getByLabel("Short descriptive label").fill("Review project");
    await page
      .getByRole("button", { name: "Save memory", exact: true })
      .click();
    await expect(
      page.getByRole("heading", { name: "Review project" }),
    ).toBeVisible();
    await nav(page, "Assistant");
    await send("remember project Atlas");
    await page.getByRole("link", { name: "Review memory proposal" }).click();
    await page.getByRole("button", { name: "Accept proposal" }).click();
    await expect(
      page.getByText("project · Saved", { exact: false }),
    ).toBeVisible();
    await nav(page, "Settings");
    await page.getByLabel("Language", { exact: true }).fill("English");
    await page.getByRole("button", { name: "Save language" }).click();
    await expect(page.getByText("Language saved.")).toBeVisible();
    await nav(page, "Schedules");
    await page.getByRole("button", { name: "New schedule" }).click();
    await dialog.getByLabel("Schedule name").fill("Review agenda");
    await dialog.getByLabel("First occurrence").fill("2090-02-10T12:30");
    await dialog.getByLabel("IANA timezone").fill("UTC");
    await dialog.getByRole("button", { name: "Save schedule" }).click();
    await page.getByRole("button", { name: /Review agenda/ }).click();
    await page.getByRole("button", { name: "Pause", exact: true }).click();
    await expect(page.getByRole("button", { name: "Resume" })).toBeVisible();
    await page.getByRole("button", { name: "Resume" }).click();
    await expect(
      page.getByRole("button", { name: "Pause", exact: true }),
    ).toBeVisible();
    await shot(page, "agenda");
    const accessibility = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21aa"])
      .analyze();
    expect(accessibility.violations.map((v) => v.id)).toEqual([]);
    await page.setViewportSize({ width: 375, height: 812 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.setViewportSize({ width: 1280, height: 800 });
    await nav(page, "Devices");
    await page.getByRole("button", { name: /Review PC.*online/ }).click();
    await page
      .getByRole("combobox", { name: "Action", exact: true })
      .selectOption("take_screenshot");
    let attempts = 0;
    await page.route("**/api/command", (route) => {
      attempts++;
      return route.abort("failed");
    });
    await page.getByRole("button", { name: "Review action" }).click();
    expect(attempts).toBe(0);
    await dialog.getByRole("button", { name: "Submit action" }).click();
    await expect(
      page.getByText(/Submission could not be confirmed/),
    ).toBeVisible();
    expect(attempts).toBe(1);
    page.once("dialog", (d) => d.accept());
    await page.getByRole("button", { name: "Rotate credential" }).click();
    await expect(
      dialog.getByRole("heading", { name: "Device credential" }),
    ).toBeVisible();
    await dialog.getByRole("button", { name: "Done" }).click();
    await expect(
      page.getByRole("button", { name: "Review action" }),
    ).toBeDisabled();
    page.once("dialog", (d) => d.accept());
    await page.getByRole("button", { name: "Revoke device" }).click();
    await expect(
      page.getByRole("button", { name: /Review PC.*revoked/ }),
    ).toBeVisible();
    await nav(page, "Notifications");
    await page.getByRole("button", { name: "Refresh notifications" }).click();
    await expect(
      page.getByRole("heading", { name: "Device revoked" }),
    ).toBeVisible();
    await expect(
      page.getByRole("heading", { name: "Workflow completed" }),
    ).toBeVisible();
    await page.getByRole("button", { name: "Mark all as read" }).click();
    await expect(page.getByText("0 unread", { exact: true })).toBeVisible();
    await page.evaluate(() => {
      class TestNotification {
        static permission = "granted";
        static async requestPermission() {
          document.body.dataset.permissionRequests = "1";
          return "granted";
        }
        constructor(title: string) {
          document.body.dataset.lastAlert = title;
        }
        close() {}
      }
      Object.defineProperty(window, "Notification", {
        configurable: true,
        value: TestNotification,
      });
    });
    await expect(page.locator("body")).not.toHaveAttribute(
      "data-permission-requests",
      "1",
    );
    await page.getByRole("button", { name: "Enable browser alerts" }).click();
    await expect(page.locator("body")).toHaveAttribute(
      "data-permission-requests",
      "1",
    );
    await page.context().setOffline(true);
    const login = await request.post("/api/auth/login", {
      form: { username: "Workspace", password: pass },
    });
    const account = await login.json();
    const enrolled = await request.post("/api/devices/register", {
      headers: { Authorization: "Bearer " + account.access_token },
      data: { device_name: "Reconnect fixture" },
    });
    expect(enrolled.status()).toBe(201);
    await page.context().setOffline(false);
    await expect(page.getByText("1 unread", { exact: true })).toBeVisible();
    await expect(page.locator("body")).toHaveAttribute(
      "data-last-alert",
      "Device enrolled",
    );
    if (process.env.V43_CAPTURE) {
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({ path: "../docs/v4.3/notifications.png" });
    }
    await page.getByLabel("credential", { exact: true }).uncheck();
    await page
      .getByRole("button", { name: "Save notification preferences" })
      .click();
    await expect(
      page.getByText("Notification preferences saved."),
    ).toBeVisible();
  } finally {
    agent.kill();
  }
});
