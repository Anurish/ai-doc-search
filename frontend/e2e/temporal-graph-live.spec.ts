import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { openConversation, selectDocuments, setup, submit, upload } from "./support/research";

type Fixture = {
  documents: { id: string; text: string }[];
  questions: { id: string; question: string; date: string }[];
  expected?: string[];
  forbidden?: string[];
};

for (const provider of ["groq", "gemini"] as const) {
  test(`held-out temporal graph research with ${provider}`, async ({ page }, testInfo) => {
    test.skip(!process.env.DOCUMIND_LIVE_EVAL, "Requires consented live provider verification");
    test.setTimeout(180_000);
    const confirmation = process.env.DOCUMIND_LIVE_EVAL === "confirmation";
    const filename = confirmation ? "temporal-graph-confirmation.json" : "temporal-graph-held-out.json";
    const fixture: Fixture = JSON.parse(readFileSync(resolve("..", "tests", "retrieval", filename), "utf8"));
    await setup(page);
    const names = confirmation ? fixture.documents.map((doc) => doc.id) : ["berth-revision", "entry-form", "safety-lead"];
    for (const item of fixture.documents.filter((doc) => names.includes(doc.id))) {
      await upload(page, `${item.id}.txt`, item.text);
    }
    await page.getByText("Policy versions and validity", { exact: true }).click();
    for (const name of names) {
      await page.getByLabel("Policy document").selectOption({ label: `${name}.txt` });
      await page.getByLabel("Valid from (inclusive)").fill("2030-04-01");
      await page.getByLabel("Confirmed open-ended").check();
      await page.getByRole("button", { name: "Save policy metadata" }).click();
      await expect(page.getByText("Policy metadata saved.")).toBeVisible();
    }

    await openConversation(page);
    const documentIds = await selectDocuments(page, names.map((name) => `${name}.txt`));
    await page.locator(".researchOptions summary").click();
    await page.getByLabel("Mode").selectOption("agent");
    await page.getByLabel("Provider").selectOption(provider);
    const question = fixture.questions.find((item) => item.id === (confirmation ? "clearance" : "boundary"))!;
    await page.getByLabel("Policy effective on").fill(question.date);
    const result = await submit(page, question.question, documentIds, provider);
    const trace = result.body.execution_trace;
    const disclosed = {
      fixture: question.id, provider, model: trace.model, status: trace.status, outcome: trace.outcome,
      calls: trace.provider_calls, tools: trace.retrieval, answer: result.body.content,
      sources: result.body.citations.map((citation: { document_name: string; page_number: number | null }) =>
        ({ document: citation.document_name, page: citation.page_number })),
    };
    console.log(`LIVE EVALUATION ${JSON.stringify(disclosed)}`);
    await testInfo.attach("live outcome", { body: JSON.stringify(disclosed, null, 2), contentType: "application/json" });
    if (trace.status === "blocked") {
      await expect(result.answer).toContainText("Agentic research could not be completed.");
      test.skip(true, `BLOCKED: ${trace.outcome}`);
    }
    expect(trace.status).toBe("complete");
    const answer = result.answer.locator(".answerText");
    for (const required of fixture.expected ?? ["07:15", "safety lead", "port superintendent"]) {
      await expect(answer).toContainText(required, { ignoreCase: true });
    }
    for (const forbidden of fixture.forbidden ?? ["starting at 07:15", "at or after 07:15"]) {
      await expect(answer).not.toContainText(forbidden, { ignoreCase: true });
    }
    expect(result.body.citations.length).toBeGreaterThanOrEqual(2);
  });
}
