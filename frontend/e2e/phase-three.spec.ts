import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("binds cloud consent to the current question and selection", async ({ page }) => {
  test.setTimeout(150_000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));

  await page.goto("/register");
  await page.getByLabel("Full name").fill("Synthetic research browser");
  await page.getByLabel("Email").fill(`phase3-${randomUUID()}@example.com`);
  const password = randomUUID();
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/app$/);
  await page.getByPlaceholder("Organization name").fill("Synthetic research");
  await page.getByPlaceholder("organization-slug").fill(`research-${randomUUID()}`);
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByPlaceholder("Workspace name").fill("Research lab");
  await page.getByPlaceholder("workspace-slug").fill("lab");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: "Research lab" })).toBeVisible();

  for (const [name, value] of [["lab.txt", "54 degrees"], ["annex.txt", "28 degrees"]]) {
    await page.locator('input[type="file"]').setInputFiles({
      name, mimeType: "text/plain", buffer: Buffer.from(`The target temperature is ${value}.`),
    });
    await expect(page.locator(".documentRow").filter({ hasText: name })
      .getByText("completed", { exact: true })).toBeVisible({ timeout: 90_000 });
  }

  await page.getByRole("button", { name: "AI Assistant" }).click();
  await page.getByRole("button", { name: "New conversation" }).click();
  const input = page.getByLabel("Ask your documents");
  await input.fill("What is the target temperature?");
  await page.locator(".researchOptions summary").click();
  await page.getByLabel("Mode").selectOption("agent");
  await page.getByLabel("Provider").selectOption("gemini");
  const consent = page.getByRole("checkbox", { name: /Allow Gemini/ });
  await consent.check();
  await page.locator(".scopePicker summary").click();
  const selected = page.getByRole("checkbox", { name: "lab.txt" });
  const sourceId = await selected.inputValue();
  await selected.check();
  await expect(consent).not.toBeChecked();
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Authorize Gemini" })).toBeVisible();
  await consent.check();
  const responsePromise = page.waitForResponse((response) =>
    response.url().endsWith("/chat") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Send question" }).click();
  await page.getByRole("button", { name: "Approve research" }).click();
  const response = await responsePromise;
  expect(response.request().postDataJSON()).toMatchObject({
    mode: "agent", allow_cloud: true, cloud_providers: ["gemini"], document_ids: [sourceId],
  });
  expect(response.ok()).toBe(true);
  const answer = page.getByLabel("DocuMind answer");
  await expect(answer).toContainText("54 degrees");
  await expect(answer).toContainText("lab.txt");
  await expect(answer).not.toContainText("annex.txt");
  await answer.getByText("Execution details").click();
  await expect(answer.getByText(/hybrid search|semantic search|keyword search/).first()).toBeVisible();
  await expect(consent).not.toBeChecked();

  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(0);
  await page.getByLabel("Provider").selectOption("groq");
  await input.fill("Is the archive online?");
  await page.getByRole("checkbox", { name: /Allow Groq/ }).check();
  await page.getByRole("button", { name: "Send question" }).click();
  await page.getByRole("button", { name: "Approve research" }).click();
  await expect(page.getByLabel("DocuMind answer")).toContainText("could not be completed", {
    timeout: 60_000,
  });
  expect(errors).toEqual([]);
});

