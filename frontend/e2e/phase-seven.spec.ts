import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

async function setup(page: Page) {
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Phase 7 synthetic reader");
  await page.getByLabel("Email").fill(`phase7-${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill(randomUUID());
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

const benefits = "Employees receive 18 days of annual allowance. At most 4 unused days carry over. Training reimbursement is 800 credits.";
const agreement = "The service contract renews on March 15 with 60 days of notice. The contract provides 120 support hours.";

async function upload(page: Page, name: string, text: string) {
  await page.locator('input[type="file"]').setInputFiles({
    name, mimeType: "text/plain", buffer: Buffer.from(text),
  });
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await expect(page.locator(".documentRow").filter({ hasText: name })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 90_000 });
}

async function openConversation(page: Page) {
  await page.getByRole("button", { name: "AI Assistant" }).click();
  await page.getByRole("button", { name: "+ New conversation", exact: true }).click();
}

async function selectDocuments(page: Page, names: string[]) {
  const picker = page.locator(".scopePicker");
  await picker.locator("summary").click();
  const options = picker.getByRole("checkbox");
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

async function submit(page: Page, question: string, documentIds: string[], provider?: string) {
  await page.getByLabel("Ask your documents").fill(question);
  if (provider) await page.getByRole("checkbox", { name: /Allow (Gemini|Groq)/ }).check();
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

test("local scope, citation details, persistence, memory clear and deletion", async ({ page }) => {
  test.setTimeout(240_000);
  const errors: string[] = [];
  const failed: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("response", (response) => { if (response.status() >= 500) failed.push(String(response.status())); });
  await setup(page);
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  page.on("requestfailed", (request) => {
    const failure = request.failure()?.errorText;
    if (failure && failure !== "net::ERR_ABORTED") failed.push(failure);
  });
  await upload(page, "benefits.txt", benefits);
  await upload(page, "agreement.txt", agreement);
  await page.getByLabel("Preview document").selectOption({ label: "benefits.txt" });
  await expect(page.getByLabel("Document preview")).toContainText(benefits);
  await openConversation(page);
  const firstIds = await selectDocuments(page, ["benefits.txt"]);
  const first = await submit(page, "What are the employee benefits?", firstIds);
  expect(first.body.execution_trace).toMatchObject({
    retrieval: ["hybrid"], citations: "verified", provider_calls: 0,
  });
  await first.answer.getByText("benefits.txt", { exact: true }).click();
  await expect(first.answer.locator("blockquote")).toHaveText(benefits);
  const nextIds = await selectDocuments(page, ["agreement.txt"]);
  const next = await submit(page, "When does the contract renew?", nextIds);
  expect(next.path).toBe(first.path);
  await next.answer.getByText("agreement.txt", { exact: true }).click();
  await expect(next.answer.locator("blockquote")).toHaveText(agreement);
  await expect(next.answer).not.toContainText("benefits.txt");
  await page.reload();
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(2);
  await page.getByText("Research options", { exact: true }).click();
  await page.getByRole("button", { name: "Clear research memory" }).click();
  await expect(page.getByText("Research memory cleared for this conversation.")).toBeVisible();
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(2);
  await page.getByRole("navigation", { name: "Workspace navigation" })
    .getByRole("button", { name: "Documents" }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Delete agreement.txt" }).click();
  await expect(page.locator(".documentRow").filter({ hasText: "agreement.txt" })).toHaveCount(0);
  await page.getByRole("button", { name: "AI Assistant" }).click();
  await expect(page.getByLabel("DocuMind answer").last()).toContainText("evidence that is no longer available");
  await page.getByText("Research options", { exact: true }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Delete conversation" }).click();
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(0);
  expect(errors).toEqual([]);
  expect(failed).toEqual([]);
});

test("a lost local response replays one committed turn", async ({ page }) => {
  await setup(page);
  await openConversation(page);
  const input = page.getByLabel("Ask your documents");
  const question = "Is there a published notice period?";
  let firstResult: { id: string } | undefined;
  await page.route("**/chat", async (route) => {
    const response = await route.fetch();
    expect(response.ok()).toBe(true);
    firstResult = await response.json();
    await route.abort("connectionreset");
  }, { times: 1 });
  await input.fill(question);
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.locator(".workspaceError")).toBeVisible();
  await expect(input).toHaveValue(question);
  const retry = await submit(page, question, []);
  expect(retry.body.id).toBe(firstResult?.id);
  expect(retry.body.replayed).toBe(true);
  await page.reload();
  await expect(page.getByLabel("Your question")).toHaveCount(1);
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(1);
});

test("cloud decline and expiration stop dispatch", async ({ page }) => {
  await setup(page);
  await openConversation(page);
  await page.getByText("Research options", { exact: true }).click();
  await page.getByLabel("Mode").selectOption("agent");
  const input = page.getByLabel("Ask your documents");
  const consent = page.getByRole("checkbox", { name: /Allow (Gemini|Groq)/ });
  const dispatched: string[] = [];
  page.on("request", (request) => { if (request.url().endsWith("/chat")) dispatched.push(request.url()); });
  await input.fill("Does this workspace establish the renewal date?");
  await consent.check();
  await page.getByRole("button", { name: "Send question" }).click();
  await page.getByRole("button", { name: "Decline research" }).click();
  await expect(page.getByText("Cloud research declined.", { exact: true })).toBeVisible();
  await expect(input).toHaveValue("Does this workspace establish the renewal date?");
  await page.clock.install();
  await consent.check();
  await page.getByRole("button", { name: "Send question" }).click();
  await expect(page.getByRole("button", { name: "Approve research" })).toBeVisible();
  await page.clock.fastForward("05:01");
  await expect(page.getByRole("alert").filter({ hasText: "Cloud approval expired" })).toBeVisible();
  expect(dispatched).toEqual([]);
});

test("pending browser approval survives an isolated API restart", async ({ page }) => {
  const container = process.env.DOCUMIND_PHASE7_RESTART_CONTAINER;
  test.skip(!container, "Requires the isolated API container.");
  test.setTimeout(150_000);
  await setup(page);
  await openConversation(page);
  await page.getByText("Research options", { exact: true }).click();
  await page.getByLabel("Mode").selectOption("agent");
  await page.getByLabel("Provider").selectOption("groq");
  await page.getByLabel("Ask your documents").fill("Does the selected evidence specify a filing interval?");
  await page.getByRole("checkbox", { name: /Allow Groq/ }).check();
  const approvalPending = page.waitForResponse((response) =>
    response.url().endsWith("/research-approval") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Send question" }).click();
  const approvalResponse = await approvalPending;
  expect(approvalResponse.ok()).toBe(true);
  await expect(page.getByRole("button", { name: "Approve research" })).toBeVisible();
  await promisify(execFile)("docker", ["--context", "desktop-linux", "restart", container!]);
  const ready = new URL("/health/ready", approvalResponse.url()).toString();
  await expect.poll(async () => {
    try { return (await page.request.get(ready, { timeout: 2000 })).ok(); }
    catch { return false; }
  }, { timeout: 60_000 }).toBe(true);
  const answerPending = page.waitForResponse((response) =>
    response.url().endsWith("/chat") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Approve research" }).click();
  const response = await answerPending;
  expect(response.ok()).toBe(true);
  const before = await response.json();
  expect(before.execution_trace.provider).toBe("groq");
  expect(before.execution_trace.provider_calls).toBeGreaterThan(0);
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(1);
  await page.reload();
  await expect(page.getByLabel("DocuMind answer")).toHaveCount(1);
  await page.getByText("Execution details", { exact: true }).click();
  await expect(page.getByText(before.execution_trace.correlation_id, { exact: true })).toBeVisible();
});

test("configured semantic memory is opt-in and clears from future turns", async ({ page }) => {
  test.skip(process.env.DOCUMIND_PHASE7_SEMANTIC !== "1", "Requires the isolated pgvector store.");
  test.setTimeout(180_000);
  await setup(page);
  await openConversation(page);
  for (const topic of ["freight freight", "cargo", "routing", "delivery"]) {
    await submit(page, `Which ${topic} records are available?`, []);
  }
  await page.getByText("Research options", { exact: true }).click();
  await page.getByLabel("Mode").selectOption("agent");
  await page.getByLabel("Provider").selectOption("groq");
  const semantic = page.getByRole("checkbox", { name: "Use long-term semantic memory for this request" });
  await expect(semantic).not.toBeChecked();
  await semantic.check();
  const recall = await submit(page, "Which freight records were discussed?", [], "groq");
  expect(recall.body.execution_trace.semantic_lookup).toBe(true);
  await page.getByRole("button", { name: "Clear research memory" }).click();
  await expect(page.getByText("Research memory cleared for this conversation.")).toBeVisible();
  const cleared = await submit(page, "Which freight records were discussed earlier?", [], "groq");
  expect(cleared.body.execution_trace).toMatchObject({
    semantic_lookup: false, recent_questions: 0, episodic_questions: 0,
  });
});

test("partial provider result renders only approved claims and opens the citation", async ({ page }) => {
  test.skip(process.env.DOCUMIND_PHASE7_BROWSER_FIXTURE !== "1", "Requires the isolated provider fixture.");
  test.setTimeout(180_000);
  await setup(page);
  await upload(page, "benefits.txt", benefits);
  await openConversation(page);
  await page.getByText("Research options", { exact: true }).click();
  await page.getByLabel("Mode").selectOption("agent");
  await page.getByLabel("Provider").selectOption("groq");
  const ids = await selectDocuments(page, ["benefits.txt"]);
  const result = await submit(page, "What is the annual allowance and does it vary seasonally?", ids, "groq");
  expect(result.body.execution_trace).toMatchObject({
    status: "partial", provider_calls: 3, reported_tokens: 30, usage_reports: 3,
    citations: "verified", retrieval: ["hybrid"], discovered: 1,
  });
  await expect(result.answer).toContainText("18 days of annual allowance");
  await expect(result.answer).toContainText("Some findings could not be verified");
  await expect(result.answer).not.toContainText("doubles in summer");
  await result.answer.getByRole("link", { name: "Open source 1" }).click();
  await expect(result.answer.locator("blockquote")).toHaveText(benefits);
});

test("live Gemini follow-ups keep objectives, assumptions and evidence scoped", async ({ page }) => {
  test.skip(process.env.DOCUMIND_PHASE7_LIVE !== "1", "Requires live Gemini availability.");
  test.setTimeout(600_000);
  await setup(page);
  await upload(page, "benefits.txt", benefits);
  await upload(page, "agreement.txt", agreement);
  await openConversation(page);
  await page.getByText("Research options", { exact: true }).click();
  await page.getByLabel("Mode").selectOption("agent");
  await page.getByLabel("Provider").selectOption("gemini");
  const firstIds = await selectDocuments(page, ["benefits.txt"]);
  await expect((await submit(page, "What is the annual employee allowance?", firstIds, "gemini")).answer)
    .toContainText("18");
  await expect((await submit(page, "How many unused days can carry over?", firstIds, "gemini")).answer)
    .toContainText("4");
  const nextIds = await selectDocuments(page, ["agreement.txt"]);
  const renewal = await submit(page, "When does the contract renew?", nextIds, "gemini");
  await expect(renewal.answer).toContainText("March 15");
  expect(renewal.body.citations.every((source: { document_id: string }) =>
    nextIds.includes(source.document_id))).toBe(true);
  await renewal.answer.getByRole("link", { name: "Open source 1" }).click();
  await expect(renewal.answer.locator("blockquote").first()).toContainText("March 15");
  await expect((await submit(page, "How many support hours remain if 35 hours were used?", nextIds, "gemini")).answer)
    .toContainText("85");
  const changed = await submit(page, "How many support hours remain if 55 hours were used?", nextIds, "gemini");
  await expect(changed.answer).toContainText("65");
  expect(changed.body.execution_trace.calculations).toBeGreaterThan(0);
  const both = await selectDocuments(page, ["benefits.txt", "agreement.txt"]);
  const combined = await submit(page, "State the employee carryover limit and the contract renewal date.", both, "gemini");
  expect(new Set(combined.body.citations.map((source: { document_id: string }) => source.document_id)))
    .toEqual(new Set(both));
  const unrelated = await submit(page, "Do the documents establish a tunnel inspection interval?", both, "gemini");
  expect(unrelated.body.execution_trace.status).toBe("complete");
  expect(unrelated.body.citations).toEqual([]);
  await expect(unrelated.answer).not.toContainText("March 15");
});
