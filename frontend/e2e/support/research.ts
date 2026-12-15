import { randomUUID } from "node:crypto";
import { expect, type Page } from "@playwright/test";

export async function setup(page: Page) {
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Phase 7 synthetic reader");
  await page.getByLabel("Email").fill(`phase7-${randomUUID()}@example.com`);
  const password = randomUUID();
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/app$/, { timeout: 15_000 });
  await page.getByPlaceholder("Organization name").fill("Phase 7 verification");
  await page.getByPlaceholder("organization-slug").fill(`phase7-${randomUUID()}`);
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByPlaceholder("Workspace name").fill("Synthetic library");
  await page.getByPlaceholder("workspace-slug").fill("synthetic");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: "Synthetic library" })).toBeVisible();
}

export async function upload(page: Page, name: string, text: string) {
  await page.locator('input[type="file"]').setInputFiles({
    name, mimeType: "text/plain", buffer: Buffer.from(text),
  });
  await expect(page.locator(".documentRow").filter({ hasText: name })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 90_000 });
}

export async function openConversation(page: Page) {
  await page.getByRole("button", { name: "AI Assistant" }).click();
  await page.getByRole("button", { name: "+ New conversation", exact: true }).click();
}

export async function selectDocuments(page: Page, names: string[]) {
  const picker = page.locator(".scopePicker");
  await picker.locator("summary").click();
  const options = picker.locator(".scopeRows").getByRole("checkbox");
  const ids: string[] = [];
  for (const option of await options.all()) {
    const label = (await option.locator("..").innerText()).trim();
    const selected = names.includes(label);
    await option.setChecked(selected);
    if (selected) ids.push(await option.inputValue());
  }
  await picker.locator("summary").press("Escape");
  expect(ids).toHaveLength(names.length);
  return ids;
}

export async function submit(page: Page, question: string, documentIds: string[], provider?: string) {
  await page.getByLabel("Ask your documents").fill(question);
  if (provider) await page.getByRole("checkbox", { name: /Allow (Gemini|Groq|OpenAI)/ }).check();
  const pending = page.waitForResponse((response) =>
    response.url().endsWith("/chat") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Send question" }).click();
  if (provider) await page.getByRole("button", { name: "Approve research" }).click();
  const response = await pending;
  expect(response.ok()).toBe(true);
  const payload = response.request().postDataJSON();
  expect(payload).toMatchObject({
    question, mode: provider ? "agent" : "basic", cloud_providers: provider ? [provider] : [],
  });
  expect([...payload.document_ids].sort()).toEqual([...documentIds].sort());
  const body = await response.json();
  expect(body.execution_trace.correlation_id).toBe(payload.request_id);
  expect(response.headers()["x-request-id"]).toBe(payload.request_id);
  const answer = page.getByLabel("DocuMind answer").last();
  const panel = answer.locator(".executionDetails");
  await panel.locator("summary").click();
  await expect(panel).toContainText(body.execution_trace.correlation_id);
  await expect(panel).toContainText(body.execution_trace.status);
  return { answer, body, path: response.url() };
}
