import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { openConversation, selectDocuments, setup, submit } from "./support/research";

const filename = "Cedarworks-Company-Policy.pdf";

test("Automatic presents concise Cedarworks findings and escalates gaps with consent", async ({ page }) => {
  test.setTimeout(240_000);
  const browserErrors: string[] = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("requestfailed", (request) => browserErrors.push(`${request.method()} ${request.url()}`));
  await setup(page);
  await page.locator('input[type="file"]').setInputFiles(resolve("..", "samples", filename));
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await expect(page.locator(".documentRow").filter({ hasText: filename })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 180_000 });
  await openConversation(page);
  const documents = await selectDocuments(page, [filename]);
  const options = page.locator(".researchOptions");
  if (!(await options.evaluate((element) => (element as HTMLDetailsElement).open))) await options.locator("summary").click();
  const controls = page.locator(".researchControls");
  await expect(controls.getByLabel("Mode")).toHaveValue("auto");

  const cases = [
    {
      question: "What is the annual professional training budget?",
      expected: "$750 annual budget", page: "Page 2", unrelated: "$60 per day",
    },
    {
      question: "How many paid annual leave days do full-time employees receive?",
      expected: "18 paid annual leave days per calendar year", page: "Page 1", unrelated: "$60 per day",
    },
    {
      question: "What authorization is necessary before an employee performs their duties from a foreign country?",
      expected: "advance written approval from HR and IT", page: "Page 1", unrelated: "$750 annual budget",
    },
    {
      question: "What are the eligibility and approval requirements for professional training?",
      expected: "90 calendar days of employment", extra: "approval is required before enrollment",
      page: "Page 2", unrelated: "$60 per day",
    },
  ];

  for (const item of cases) {
    const result = await submit(page, item.question, documents);
    expect(result.body.execution_trace).toMatchObject({ mode: "basic", provider: null, retrieval: ["hybrid"] });
    const answer = result.answer.locator(".answerText");
    await expect(answer).toContainText(item.expected);
    if (item.extra) await expect(answer).toContainText(item.extra);
    await expect(answer).toContainText(item.page);
    await expect(answer).not.toContainText(item.unrelated);
    expect((await answer.innerText()).length).toBeLessThan(700);
    const citation = answer.locator("a").first();
    await expect(citation).toBeVisible();
    await citation.click();
    const source = result.answer.locator(".sourceExcerpt[open]");
    await expect(source).toContainText(item.expected);
  }

  const maternityQuestion = "What is the company's paid maternity leave entitlement?";
  await page.getByLabel("Ask your documents").fill(maternityQuestion);
  const planResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/research-plan"));
  await page.getByRole("button", { name: "Send question" }).click();
  const plan = await (await planResponse).json();
  expect(plan.sufficient).toBe(false);
  expect(plan.approval).toBeTruthy();
  await expect(page.getByRole("button", { name: "Approve research" })).toBeVisible();
  const localAnswerResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/chat"));
  await page.getByRole("button", { name: "Decline research" }).click();
  const localAnswer = await (await localAnswerResponse).json();
  const maternityCard = page.getByLabel("DocuMind answer").last();
  await expect(maternityCard).toContainText("Cloud research was declined. Showing only relevant local evidence.");
  await expect(maternityCard.locator(".answerText")).not.toContainText("18 paid annual leave days");
  expect(localAnswer.execution_trace).toMatchObject({ mode: "basic", status: "partial", provider: null });

  await page.getByRole("button", { name: "+ New conversation", exact: true }).click();
  await selectDocuments(page, [filename]);
  const compareQuestion = "Compare the approval requirements for overseas remote work, equipment purchases and professional training.";
  const availableProviders = await controls.getByLabel("Provider").locator("option").evaluateAll((options) =>
    options.map((option) => (option as HTMLOptionElement).value));
  const provider = availableProviders.includes("openai") ? "openai" : availableProviders[0];
  expect(provider).toBeTruthy();
  await controls.getByLabel("Provider").selectOption(provider);
  await page.getByLabel("Ask your documents").fill(compareQuestion);
  const approvalRequest = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/research-approval"));
  await page.getByRole("button", { name: "Send question" }).click();
  expect((await approvalRequest).ok()).toBe(true);
  await expect(page.getByRole("button", { name: "Approve research" })).toBeVisible();

  const agentResponse = page.waitForResponse((response) =>
    response.request().method() === "POST" && response.url().endsWith("/chat"));
  await page.getByRole("button", { name: "Approve research" }).click();
  const agent = await (await agentResponse).json();
  expect(agent.execution_trace.mode).toBe("agent");
  expect(agent.execution_trace.provider).toBe(provider);
  const agentCard = page.getByLabel("DocuMind answer").last();
  if (agent.execution_trace.status === "blocked" || agent.execution_trace.status === "failed") {
    await expect(agentCard).toContainText("Agentic research could not be completed.");
    await expect(agentCard).toContainText("Relevant local evidence is shown");
    const localAnswer = agentCard.locator(".answerText");
    await expect(localAnswer).toContainText("advance written approval from HR and IT");
    await expect(localAnswer).toContainText("equipment purchases");
    await expect(localAnswer).toContainText("approved training and exams");
    await expect(localAnswer).not.toContainText("The comparison is");
    await expect(localAnswer.locator("a")).toHaveCount(2);
  } else {
    const answer = agentCard.locator(".answerText");
    await expect(answer).toContainText("advance written approval from HR and IT");
    await expect(answer).toContainText("equipment purchases");
    await expect(answer).toContainText("professional training");
    expect(await answer.locator("a").count()).toBeGreaterThan(0);
  }

  expect(browserErrors).toEqual([]);
});

test("Automatic uses local excerpts for an unseen paraphrase and preserves distractor scope", async ({ page }) => {
  test.setTimeout(180_000);
  await setup(page);
  await page.locator('input[type="file"]').setInputFiles(resolve("..", "samples", filename));
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await expect(page.locator(".documentRow").filter({ hasText: filename })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 180_000 });
  await openConversation(page);
  const ids = await selectDocuments(page, [filename]);
  const result = await submit(page,
    "Which approvals must be obtained before someone works remotely from overseas?", ids);
  await expect(result.answer.locator(".answerText")).toContainText("advance written approval from HR and IT");
  await expect(result.answer.locator(".answerText")).not.toContainText("Manager must approve all overnight business trips");
  expect((await result.answer.locator(".answerText").innerText()).length).toBeLessThan(700);
});
