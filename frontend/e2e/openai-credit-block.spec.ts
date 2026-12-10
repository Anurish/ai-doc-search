import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { openConversation, selectDocuments, setup, submit } from "./support/research";

test("OpenAI consent reaches the selected provider and reports its live failure without fallback", async ({ page }) => {
  test.setTimeout(180_000);
  await setup(page);
  const filename = "Cedarworks-Company-Policy.pdf";
  await page.locator('input[type="file"]').setInputFiles(resolve("..", "samples", filename));
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await expect(page.locator(".documentRow").filter({ hasText: filename })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 180_000 });
  await openConversation(page);
  const documents = await selectDocuments(page, [filename]);
  const options = page.locator(".researchOptions");
  if (!(await options.evaluate((element) => (element as HTMLDetailsElement).open))) await options.locator("summary").click();
  const controls = page.locator(".researchControls");
  await controls.getByLabel("Mode").selectOption("agent");
  await controls.getByLabel("Provider").selectOption("openai");

  const result = await submit(page,
    "What are the eligibility and approval requirements for professional training?", documents, "openai");
  expect(result.body.execution_trace).toMatchObject({ provider: "openai", model: null, status: "blocked" });
  expect(["provider_billing_unavailable", "rate_limited"]).toContain(result.body.execution_trace.outcome);
  await expect(result.answer).toContainText(/Agentic research could not be completed\./);
  await expect(result.answer).not.toContainText("Groq");
  await expect(result.answer.locator(".executionDetails")).toContainText("openai");
  await expect(result.answer.locator(".executionDetails")).toContainText("model ID unavailable");
});
