import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { openConversation, selectDocuments, setup, submit, upload } from "./support/research";

type HistoricalCases = {
  documents: { id: string; content: string }[];
  cases: { id: string; question: string; scope: string[]; conversation: string }[];
};

const historical: HistoricalCases = JSON.parse(
  readFileSync(resolve(process.cwd(), "../tests/phase8/historical.json"), "utf-8"),
);

async function library(page: Page, names: Set<string>) {
  await setup(page);
  for (const document of historical.documents.filter((item) => names.has(item.id))) {
    await upload(page, document.id + ".txt", document.content);
  }
}

test("historical Phase 8 questions keep their browser scopes and conversation IDs", async ({ page }) => {
  test.setTimeout(420_000);
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await library(page, new Set(historical.documents.map((item) => item.id)));
  let conversation = "";
  let currentPath = "";
  const paths = new Set<string>();
  for (const item of historical.cases) {
    if (conversation !== item.conversation) {
      if (conversation) {
        await page.getByRole("button", { name: "+ New conversation", exact: true }).click();
      } else {
        await openConversation(page);
      }
      conversation = item.conversation;
      currentPath = "";
    }
    const scope = new Set(item.scope.map((doc) => doc + ".txt"));
    const documents = await selectDocuments(page, [...scope]);
    const { answer, body, path } = await submit(page, item.question, documents);
    expect(body.execution_trace).toMatchObject({
      mode: "basic", provider_calls: 0, status: "complete", retrieval: ["hybrid"],
    });
    expect(body.citations.length).toBeGreaterThan(0);
    expect(body.citations.every((citation: { document_name: string; document_id: string }) =>
      scope.has(citation.document_name) && documents.includes(citation.document_id))).toBe(true);
    if (currentPath) {
      expect(path).toBe(currentPath);
    } else {
      expect(paths.has(path)).toBe(false);
      currentPath = path;
      paths.add(path);
    }
    if (item.id === "switch-renewal") {
      await expect(answer).not.toContainText("employee-leave.txt");
      await expect(answer).not.toContainText("training-allowance.txt");
      const citation = answer.locator(".sourceExcerpt").filter({ hasText: "licensor-terms.txt" });
      await citation.getByText("licensor-terms.txt", { exact: true }).click();
      await expect(citation.locator("blockquote")).toContainText("at least 45 days");
      await page.reload();
      await expect(page.getByLabel("Your question")).toHaveCount(2);
    }
    await test.info().attach(item.id, {
      body: JSON.stringify(body.execution_trace), contentType: "application/json",
    });
  }
  expect(pageErrors).toEqual([]);
});

test("historical Phase 8 browser cloud probe reports the actual Gemini result", async ({ page }) => {
  test.skip(process.env.DOCUMIND_PHASE8_LIVE_BROWSER !== "1", "Requires an isolated live provider run.");
  test.setTimeout(180_000);
  const item = historical.cases.find((value) => value.id === "benefits")!;
  await library(page, new Set(item.scope));
  await openConversation(page);
  const documents = await selectDocuments(page, item.scope.map((doc) => doc + ".txt"));
  await page.getByText("Research options", { exact: true }).click();
  await page.getByLabel("Mode").selectOption("agent");
  await page.getByLabel("Provider").selectOption("gemini");
  const { answer, body } = await submit(page, item.question, documents, "gemini");
  await test.info().attach("gemini-browser-result", {
    body: JSON.stringify({ content: body.content, citations: body.citations, trace: body.execution_trace }),
    contentType: "application/json",
  });
  if (body.execution_trace.status === "blocked") {
    await expect(answer).toContainText("Agentic research could not be completed");
    test.info().annotations.push({ type: "live acceptance blocked", description: body.execution_trace.outcome });
    return;
  }
  await expect(answer).toContainText("18");
  await expect(answer).toContainText("750");
  expect(body.citations.every((source: { document_id: string }) =>
    documents.includes(source.document_id))).toBe(true);
});
