import { expect, test } from "@playwright/test";
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { setup, openConversation, selectDocuments } from "./support/research";

test("Groq failure retains graph passages and requires new Gemini approval", async ({page,request,baseURL}) => {
  test.skip(baseURL !== "http://127.0.0.1:43300" || !process.env.DOCUMIND_FAILURE_FIXTURE);
  test.setTimeout(370000);
  expect(await (await request.get("http://127.0.0.1:48300/failure-test-only")).json()).toEqual({offline:true});
  await setup(page);
  const dir = resolve("../testing/manual-acceptance-asterfen/pdfs");
  const files = readdirSync(dir).filter(f => f.endsWith(".pdf")).sort();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button",{name:"Upload Files",exact:true}).click();
  await (await chooser).setFiles(files.map(f => resolve(dir,f)));
  await expect(page.locator(".pill.completed")).toHaveCount(10,{timeout:180000});
  await openConversation(page);
  await selectDocuments(page,files);
  await page.locator(".researchOptions summary").click();
  const mode = page.getByRole("combobox",{name:"Mode",exact:true});
  const provider = page.getByRole("combobox",{name:"Provider",exact:true});
  const question = page.getByLabel("Ask your documents");
  const send = page.getByRole("button",{name:"Send question"});
  const sent: string[] = [];
  page.on("request", r => {
    if (r.method()==="POST" && r.url().endsWith("/chat") && r.postDataJSON().allow_cloud)
      sent.push(r.postDataJSON().cloud_providers[0]);
  });
  const pending = () => page.waitForResponse(r => r.url().endsWith("/chat") && r.request().method()==="POST",{timeout:90000});
  await mode.selectOption("basic");
  await question.fill("An official evacuation forces a technician to stay in emergency lodging for two nights at USD 220 per night before tax. Written approval was obtained before booking. How much can be reimbursed, and which financial approval authority applies if this is the entire claim?");
  const first = pending();
  await send.click();
  expect((await first).ok()).toBeTruthy();
  await mode.selectOption("agent");
  await provider.selectOption("groq");
  const edit = "What if the hotel charges USD 250 per night instead?";
  await question.fill(edit);
  await page.getByRole("checkbox",{name:/Allow Groq/}).check();
  const second = pending();
  const start = performance.now();
  await send.click();
  const approval = page.getByLabel("Cloud approval");
  await expect(approval).toContainText("Allow Groq");
  await approval.getByText("Approve research").click();
  const response = await second;
  expect(response.ok()).toBeTruthy();
  const body = await response.json(), t = body.execution_trace;
  console.log(JSON.stringify({ms:Math.round(performance.now()-start),answer:body.content,notice:body.research_notice,
    latency:t.latency_ms,events:t.events,provider:t.provider,calls:t.provider_calls,outcome:t.outcome,
    citations:body.citations.map((c:{document_name:string,page_number:number})=>[c.document_name,c.page_number])}));
  expect(t).toMatchObject({provider:"groq",outcome:"rate_limited",provider_calls:2,
    recent_questions:1,citations:"verified",corrective_attempts:3});
  expect(t.events.some((e:{label:string,graph_paths:string[][]})=>e.label==="graph_search" &&
    e.graph_paths.some(path=>path.length>=2))).toBeTruthy();
  const card = page.getByLabel("DocuMind answer").last();
  for (const value of ["USD 228","USD 146","USD 171","Cost Centre Lead","without synthesis"])
    await expect.soft(card).toContainText(value);
  await expect(card).not.toContainText("No relevant local evidence");
  await expect(card).not.toContainText("Urgent personal leave");
  await expect(provider).toHaveValue("gemini");
  await expect(question).toHaveValue(edit);
  expect(sent).toEqual(["groq"]);
  await page.getByRole("checkbox",{name:/Allow Gemini/}).check();
  const next = page.waitForResponse(r => r.url().endsWith("/research-approval") && r.request().method()==="POST");
  await send.click();
  await expect(approval).toContainText("Allow Gemini");
  expect((await next).request().postDataJSON().request_id).not.toBe(response.request().postDataJSON().request_id);
  await approval.getByText("Decline research").click();
  await expect(provider).toBeEnabled();
  expect(sent).toEqual(["groq"]);
});
