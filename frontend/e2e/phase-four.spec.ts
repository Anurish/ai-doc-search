import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("requires fresh consent when retrying the same durable submission", async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Synthetic memory browser");
  await page.getByLabel("Email").fill(`phase4-${randomUUID()}@example.com`);
  const password = randomUUID();
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/app$/);
  await page.getByPlaceholder("Organization name").fill("Synthetic memory");
  await page.getByPlaceholder("organization-slug").fill(`memory-${randomUUID()}`);
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByPlaceholder("Workspace name").fill("Memory lab");
  await page.getByPlaceholder("workspace-slug").fill("lab");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: "Memory lab" })).toBeVisible();
  await page.getByRole("button", { name: "AI Assistant" }).click();
  await page.getByRole("button", { name: "New conversation" }).click();

  const question = "What does this workspace establish about shipment timing?";
  const input = page.getByLabel("Ask your documents");
  await input.fill(question);
  await page.locator(".researchOptions summary").click();
  await page.getByLabel("Mode").selectOption("agent");
  await page.getByLabel("Provider").selectOption("groq");
  const consent = page.getByRole("checkbox", { name: /Allow Groq/ });
  const submitted: string[] = [];
  await page.route("**/chat", async (route) => {
    submitted.push(route.request().postDataJSON().request_id);
    if (submitted.length === 1) {
      await route.abort("connectionreset");
    } else {
      await route.continue();
    }
  });

  await consent.check();
  await page.getByRole("button", { name: "Send question" }).click();
  await page.getByRole("button", { name: "Approve research" }).click();
  await expect(input).toHaveValue(question);
  await expect(consent).not.toBeChecked();
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Authorize Groq" })).toBeVisible();
  expect(submitted).toHaveLength(1);

  await consent.check();
  const responsePending = page.waitForResponse((response) =>
    response.url().endsWith("/chat") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Send question" }).click();
  await page.getByRole("button", { name: "Approve research" }).click();
  const response = await responsePending;
  expect(response.ok()).toBe(true);
  expect(submitted).toEqual([submitted[0], submitted[0]]);
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(1);

  await page.getByRole("button", { name: "Clear research memory" }).click();
  await expect(page.getByText("Research memory cleared for this conversation.")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(1);
});
