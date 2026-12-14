import { expect, test } from "@playwright/test";
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { setup, openConversation, selectDocuments } from "./support/research";

const questions = [
  "An official evacuation forces a technician to stay in emergency lodging for two nights at USD 220 per night before tax. Written approval was obtained before booking. How much can be reimbursed, and which financial approval authority applies if this is the entire claim?",
  "What if the hotel charges USD 250 per night instead?",
  "What if the technician stays for three nights instead of two?",
];

test("corrective retrieval and chained arithmetic in one conversation", async ({page, request, baseURL}) => {
  const live = process.env.DOCUMIND_APPROVED_CORRECTIVE === "gemini";
  test.skip(baseURL !== "http://127.0.0.1:43300" || (!live && !process.env.DOCUMIND_CORRECTIVE_FIXTURE));
  test.setTimeout(480000);
  const guard = await request.get("http://127.0.0.1:48300/corrective-test-only");
  if (!live) expect(await guard.json()).toEqual({offline:true});
  else expect(guard.ok()).toBeFalsy();

  await setup(page);
  const dir = resolve("../testing/manual-acceptance-asterfen/pdfs");
  const files = readdirSync(dir).filter(f => f.endsWith(".pdf")).sort();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button",{name:"Upload Files",exact:true}).click();
  await (await chooser).setFiles(files.map(f => resolve(dir, f)));
  await expect(page.locator(".pill.completed")).toHaveCount(10,{timeout:200000});
  await openConversation(page);
  await selectDocuments(page,files);
  await page.locator(".researchOptions summary").click();
  await page.getByRole("combobox",{name:"Mode",exact:true}).selectOption("agent");
  await page.getByRole("combobox",{name:"Provider",exact:true}).selectOption("gemini");

  for (const [i, q] of questions.entries()) {
    await page.getByLabel("Ask your documents").fill(q);
    await page.getByRole("checkbox",{name:/Allow Gemini/}).check();
    const pending = page.waitForResponse(r => r.url().endsWith("/chat") && r.request().method()==="POST",{timeout:90000});
    const start = performance.now();
    await page.getByRole("button",{name:"Send question"}).click();
    await expect(page.getByLabel("Cloud approval")).toContainText("Allow Gemini");
    await page.getByRole("button",{name:"Approve research"}).click();
    const response = await pending;
    expect(response.ok()).toBeTruthy();
    const b = await response.json(), t = b.execution_trace;
    console.log(JSON.stringify({i,live,ms:Math.round(performance.now()-start),answer:b.content,
      calls:t.provider_calls,tokens:live ? t.reported_tokens : null,latency:t.latency_ms,outcome:t.outcome,
      recent:t.recent_questions,calculations:t.calculations,events:t.events,
      citations:b.citations.map((c:{document_name:string,page_number:number})=>[c.document_name,c.page_number])}));
    expect(t.provider).toBe("gemini");
    expect(t.provider_calls).toBeLessThanOrEqual(7);
    expect(t.status).not.toBe("blocked");
    expect.soft(t.calculations).toBeGreaterThan(0);
    if (i) expect.soft(t.recent_questions).toBeGreaterThan(0);
    for (const n of [[440],[500,456,44],[602,627]][i]) {
      expect.soft(b.content).toContain(String(n));
    }
    if (live) {
      expect.soft(b.content).toContain(i === 2 ? "Finance Controller" : "Cost Centre Lead");
      if (i === 2) for (const n of [146,171,228]) expect.soft(b.content).toContain(String(n));
      expect.soft(t.status).toBe("complete");
    } else {
      expect.soft(t.status).toBe("partial");
      expect.soft(t.calculations).toBe([1,3,4][i]);
      expect.soft(b.citations.some((c:{document_name:string,page_number:number}) =>
        c.document_name === "05-approval-authority.pdf" && c.page_number === 1)).toBeTruthy();
      expect.soft(t.corrective_attempts).toBeGreaterThan(0);
      expect.soft(t.events.some((e:{label:string})=>e.label==="graph_search")).toBeTruthy();
      if (i) expect.soft(t.events.some((e:{label:string})=>e.label==="refresh_citations")).toBeTruthy();
    }
  }
});
