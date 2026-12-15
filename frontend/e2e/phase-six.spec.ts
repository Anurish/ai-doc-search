import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("keeps concurrent browser conversations separate", async ({ page, context }) => {
  test.setTimeout(90_000);
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Concurrent synthetic browser");
  await page.getByLabel("Email").fill(`concurrent-${randomUUID()}@example.com`);
  const password = randomUUID();
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/app$/, { timeout: 15_000 });
  await page.getByPlaceholder("Organization name").fill("Concurrent research");
  await page.getByPlaceholder("organization-slug").fill(`concurrent-${randomUUID()}`);
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByPlaceholder("Workspace name").fill("Parallel lab");
  await page.getByPlaceholder("workspace-slug").fill("parallel");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: "Parallel lab" })).toBeVisible();

  const second = await context.newPage();
  await second.goto("/app", { waitUntil: "domcontentloaded" });
  const questions = ["Independent synthetic red conversation", "Independent synthetic blue conversation"];
  const paths = await Promise.all([page, second].map(async (tab, index) => {
    await tab.getByRole("button", { name: "AI Assistant" }).click();
    await tab.getByRole("button", { name: "+ New conversation", exact: true }).click();
    await tab.getByLabel("Ask your documents").fill(questions[index]);
    const responsePending = tab.waitForResponse((response) =>
      response.url().endsWith("/chat") && response.request().method() === "POST");
    await tab.getByRole("button", { name: "Send question" }).click();
    const response = await responsePending;
    expect(response.ok()).toBe(true);
    await expect(tab.getByLabel("Your question")).toHaveText(questions[index]);
    await expect(tab.getByLabel("DocuMind answer")).toHaveCount(1);
    return response.url();
  }));
  expect(paths[0]).not.toBe(paths[1]);
});
