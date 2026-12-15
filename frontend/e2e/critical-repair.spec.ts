import { randomUUID } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { expect, test } from "@playwright/test";

type Run = {
  question: string;
  mode: "basic" | "agent";
  provider?: string;
  model?: string;
  displayed: string;
  citations: string[];
  inlineCitationLinks: number;
  tools: string[];
  correlationId?: string;
  latencyMs: number;
  httpStatus: number;
  payload?: Record<string, unknown>;
};

const cedarworks = "Cedarworks-Company-Policy.pdf";
const questions = [
  "What are the eligibility and approval requirements for professional training?",
  "How long must a recently recruited staff member attend the office before working from home?",
  "What are the company's annual leave, paid maternity leave and professional training allowances?",
  "Can I carry forward any unused portion of those benefits into the next year?",
  "I am a full-time employee who has completed 150 days of employment. My manager has approved a $950 training course, and I have already used $200 from my annual training budget. How much must I personally pay?",
  "What if the course costs $1,200 instead?",
  "Actually, I have not obtained manager approval yet. Can I enroll and claim reimbursement afterward?",
  "Explain all the restrictions and approvals applicable to overseas remote work, equipment purchases and professional training.",
  "Critically evaluate this company's policy. Identify three potential operational weaknesses, explain their consequences and recommend improvements. Distinguish facts from inferences.",
  "What notice is required for renewal?",
];

test("real UI: Local Search and Groq agent research use current selected evidence", async ({ page }) => {
  test.setTimeout(1_800_000);
  const id = randomUUID();
  const runs: Run[] = [];
  const resultsPath = process.env.DOCUMIND_CRITICAL_RESULTS ??
    resolve(process.cwd(), "test-results", "critical-repair-results.json");
  const browserErrors: string[] = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !/status of 401\b/.test(message.text())) browserErrors.push(message.text());
  });
  page.on("requestfailed", (request) => {
    const reason = request.failure()?.errorText;
    if (reason !== "net::ERR_ABORTED") browserErrors.push(`${reason} ${request.url()}`);
  });

  await page.goto("/register");
  await page.getByLabel("Full name").fill("DocuMind temporary browser evaluation");
  await page.getByLabel("Email").fill(`critical-repair-${id}@example.com`);
  const password = `${randomUUID()}Aa1!`;
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByRole("navigation", { name: "Workspace navigation" })).toBeVisible();
  await page.getByPlaceholder("Organization name").fill("Critical repair evaluation");
  await page.getByPlaceholder("organization-slug").fill(`repair-${id}`);
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByPlaceholder("Workspace name").fill("Cedarworks policy fixture");
  await page.getByPlaceholder("workspace-slug").fill(`cedarworks-${id}`);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: "Cedarworks policy fixture" })).toBeVisible();

  const picker = page.locator('input[type="file"]');
  await picker.setInputFiles(resolve("..", "samples", cedarworks));
  await expect(page.locator(".documentRow").filter({ hasText: cedarworks })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 180_000 });

  await page.getByRole("button", { name: "Search contents" }).click();
  await page.getByLabel("Local search query").fill(questions[0]);
  await page.getByRole("button", { name: "Search locally" }).click();
  await expect(page.getByLabel("Local search results").getByText(/90 calendar days of employment/))
    .toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "Close", exact: true }).click();

  await page.getByRole("button", { name: "AI Assistant" }).click();
  await page.getByRole("button", { name: "+ New conversation" }).click();
  await expect(page.getByLabel("Ask your documents")).toBeEnabled({ timeout: 30_000 });

  async function selectSources(names: string[]) {
    const picker = page.locator(".scopePicker");
    await picker.locator("summary").click();
    for (const name of [cedarworks, "tamarisk-terms.txt"]) {
      const checkbox = picker.getByRole("checkbox", { name, exact: true });
      if (!(await checkbox.count())) continue;
      if (names.includes(name)) await checkbox.check();
      else if (await checkbox.isChecked()) await checkbox.uncheck();
    }
    await page.locator(".chatToolbar").click({ position: { x: 4, y: 4 } }).catch(() => {});
  }

  async function ask(question: string, mode: "basic" | "agent", docs = [cedarworks]) {
    await selectSources(docs);
    const options = page.locator(".researchOptions");
    if (!(await options.evaluate((element) => (element as HTMLDetailsElement).open))) {
      await options.locator("summary").click();
    }
    const controls = page.locator(".researchControls");
    await controls.getByLabel("Mode").selectOption(mode);
    let provider: string | undefined;
    if (mode === "agent") {
      const providerSelect = controls.getByLabel("Provider");
      provider = await providerSelect.inputValue();
    }
    const before = await page.locator('article[aria-label="DocuMind answer"]').count();
    await page.getByLabel("Ask your documents").fill(question);
    if (mode === "agent") {
      // Typing a question deliberately clears the prior explicit cloud-consent checkbox.
      await controls.getByRole("checkbox", { name: new RegExp(`Allow ${provider}`, "i") }).check();
    }
    const started = Date.now();
    const responsePromise = page.waitForResponse((response) => {
      const url = new URL(response.url());
      return response.request().method() === "POST" && url.pathname.endsWith("/chat");
    }, { timeout: 160_000 });
    await page.getByRole("button", { name: "Send question" }).click();
    if (mode === "agent") {
      const approval = page.getByRole("button", { name: "Approve research" });
      await expect(approval).toBeVisible({ timeout: 20_000 });
      await approval.click();
    }
    const response = await responsePromise;
    const latencyMs = Date.now() - started;
    let body: Record<string, unknown>;
    try { body = await response.json(); }
    catch { body = {}; }
    let displayed = "";
    let citations: string[] = [];
    let inlineCitationLinks = 0;
    if (response.ok()) {
      const answer = page.locator('article[aria-label="DocuMind answer"]').last();
      await expect(page.locator('article[aria-label="DocuMind answer"]')).toHaveCount(before + 1, { timeout: 20_000 });
      displayed = await answer.locator(".answerText").innerText();
      inlineCitationLinks = await answer.locator(".answerText a").count();
      citations = await answer.locator(".sourceExcerpt summary").allInnerTexts();
      const details = answer.locator(".executionDetails");
      await details.locator("summary").click();
      await expect(page.locator(".thinkingIndicator")).toHaveCount(0, { timeout: 20_000 });
    } else {
      displayed = await page.getByRole("alert").allInnerTexts().then((lines) => lines.join("\n"));
    }
    const trace = body.execution_trace as Record<string, unknown> | undefined;
    const events = trace?.events as Array<Record<string, unknown>> | undefined;
    const executedTools = (events ?? []).filter((event) => event.status === "executed")
      .map((event) => String(event.label));
    const run: Run = {
      question, mode, provider, model: typeof trace?.model === "string" ? trace.model : undefined,
      displayed, citations, inlineCitationLinks, tools: executedTools,
      correlationId: (response.request().headers()["x-request-id"] ??
        (trace?.correlation_id as string | undefined)),
      latencyMs, httpStatus: response.status(),
      payload: response.request().postDataJSON(),
    };
    runs.push(run);
    console.log("CRITICAL_REPAIR_RESULT " + JSON.stringify(run));
    await mkdir(dirname(resultsPath), { recursive: true });
    await writeFile(resultsPath, JSON.stringify({ runs, browserErrors }, null, 2));
    return run;
  }

  // First three questions in local mode, through the browser chat controls.
  for (const question of questions.slice(0, 3)) await ask(question, "basic");

  if (process.env.DOCUMIND_LOCAL_ONLY === "1") {
    for (const run of runs) expect(run.inlineCitationLinks).toBeGreaterThan(0);
    const firstCitation = page.locator('article[aria-label="DocuMind answer"]').first().locator(".answerText a").first();
    const citationTarget = await firstCitation.getAttribute("href");
    await firstCitation.click();
    expect(citationTarget).toMatch(/^#source-/);
    expect(page.url()).toContain(citationTarget);
    expect(browserErrors).toEqual([]);
    console.log("LOCAL_CITATIONS_VERIFIED " + JSON.stringify(runs.map((run) => ({
      question: run.question, inlineCitationLinks: run.inlineCitationLinks,
      source: run.citations[0], correlationId: run.correlationId,
    }))));
    return;
  }

  // Agentic follow-ups Q1–Q4 stay in one conversation to exercise memory and changed objectives.
  for (const question of questions.slice(0, 4)) await ask(question, "agent");

  await page.getByRole("button", { name: "+ New conversation" }).click();
  for (const question of questions.slice(4, 7)) await ask(question, "agent");

  await page.getByRole("button", { name: "+ New conversation" }).click();
  for (const question of questions.slice(7, 9)) await ask(question, "agent");

  // Upload the historical synthetic contract fixture through the real document picker.
  await page.getByRole("button", { name: "Documents" }).click();
  await picker.setInputFiles({
    name: "tamarisk-terms.txt", mimeType: "text/plain",
    buffer: Buffer.from("Tamarisk rendering-engine agreement. Deliver renewal notice at least 45 days before term expiry. Transfer or assignment requires the licensor's prior written consent. This article sets no exclusivity terms. See the Recovery Schedule for service recovery obligations.", "utf8"),
  });
  await expect(page.locator(".documentRow").filter({ hasText: "tamarisk-terms.txt" })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 180_000 });
  await page.getByRole("button", { name: "AI Assistant" }).click();
  await page.getByRole("button", { name: "+ New conversation" }).click();
  await ask(questions[9], "agent", ["tamarisk-terms.txt"]);

  const result = { runs, browserErrors };
  await test.info().attach("critical-repair-results.json", {
    body: Buffer.from(JSON.stringify(result, null, 2)), contentType: "application/json",
  });
  console.log("CRITICAL_REPAIR_BROWSER_ERRORS " + JSON.stringify(browserErrors));
  expect(runs).toHaveLength(13);
});
