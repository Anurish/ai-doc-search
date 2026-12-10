import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { openConversation, selectDocuments, setup, submit } from "./support/research";

const cedarworks = "Cedarworks-Company-Policy.pdf";

test("Automatic uses cited local retrieval for facts and requires approval for complex work", async ({ page }) => {
  test.setTimeout(180_000);
  await setup(page);
  await page.locator('input[type="file"]').setInputFiles(resolve("..", "samples", cedarworks));
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await expect(page.locator(".documentRow").filter({ hasText: cedarworks })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 180_000 });
  await openConversation(page);
  const ids = await selectDocuments(page, [cedarworks]);
  const options = page.locator(".researchOptions");
  if (!(await options.evaluate((element) => (element as HTMLDetailsElement).open))) await options.locator("summary").click();
  const controls = page.locator(".researchControls");
  await expect(controls.getByLabel("Mode")).toHaveValue("auto");

  const factual = await submit(page,
    "What are the eligibility and approval requirements for professional training?", ids);
  expect(factual.body.execution_trace).toMatchObject({ mode: "basic", provider: null, retrieval: ["hybrid"] });
  await expect(factual.answer.locator(".answerText")).toContainText("90 calendar days of employment");
  const citations = factual.answer.locator(".answerText a");
  expect(await citations.count()).toBeGreaterThan(0);
  await citations.first().click();
  await expect(factual.answer.locator(".sourceExcerpt[open]")).toHaveCount(1);

  await controls.getByLabel("Mode").selectOption("basic");
  const forcedLocal = await submit(page,
    "Compare the approval requirements for overseas remote work, equipment purchases and professional training.", ids);
  expect(forcedLocal.body.execution_trace).toMatchObject({ mode: "basic", provider: null, provider_calls: 0 });

  await page.getByRole("button", { name: "+ New conversation", exact: true }).click();
  await expect(controls.getByLabel("Mode")).toHaveValue("auto");
  await selectDocuments(page, [cedarworks]);
  await controls.getByLabel("Provider").selectOption("openai");
  await page.getByLabel("Ask your documents").fill(
    "Compare the approval requirements for overseas remote work, equipment purchases and professional training.",
  );
  const approvalRequest = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/research-approval"));
  await page.getByRole("button", { name: "Send question" }).click();
  const approvalResponse = await approvalRequest;
  expect(approvalResponse.ok()).toBe(true);
  await expect(page.getByRole("button", { name: "Approve research" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Decline research" })).toBeVisible();
  await page.getByRole("button", { name: "Decline research" }).click();
  await expect(page.getByText("Cloud research declined.")).toBeVisible();
});
