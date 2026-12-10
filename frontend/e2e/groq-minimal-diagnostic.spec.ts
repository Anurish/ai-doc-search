import { expect, test } from "@playwright/test";
import { openConversation, selectDocuments, setup, submit, upload } from "./support/research";

test("one minimal Groq LangGraph run through the real UI", async ({ page }) => {
  test.setTimeout(150_000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("requestfailed", (request) => {
    if (request.failure()?.errorText !== "net::ERR_ABORTED") errors.push(request.failure()?.errorText ?? "request failed");
  });
  await setup(page);
  const fixture = "Vela instrument service plan. The documented support period is 18 months from activation.";
  await upload(page, "vela-diagnostic.txt", fixture);
  await openConversation(page);
  const ids = await selectDocuments(page, ["vela-diagnostic.txt"]);
  const options = page.locator(".researchOptions");
  if (!(await options.evaluate((element) => (element as HTMLDetailsElement).open))) await options.locator("summary").click();
  const controls = page.locator(".researchControls");
  await controls.getByLabel("Mode").selectOption("agent");
  const provider = await controls.getByLabel("Provider").inputValue();
  expect(provider).toBe("groq");
  const result = await submit(page, "What is the documented support period for the Vela instrument?", ids, provider);
  const displayed = await result.answer.locator(".answerText").innerText();
  const citationLinks = await result.answer.locator(".answerText a").count();
  const trace = result.body.execution_trace as Record<string, unknown>;
  const evidence = {
    displayed,
    provider,
    model: trace.model,
    status: trace.status,
    correlationId: trace.correlation_id,
    events: trace.events,
    citationLinks,
    browserErrors: errors,
  };
  console.log("GROQ_MINIMAL_BROWSER_RESULT " + JSON.stringify(evidence));
  await test.info().attach("groq-minimal-diagnostic.json", {
    body: Buffer.from(JSON.stringify(evidence, null, 2)), contentType: "application/json",
  });
  expect(errors).toEqual([]);
  expect(trace.status).toBe("complete");
  expect(displayed).toContain("18 months");
  expect(citationLinks).toBeGreaterThan(0);
});
