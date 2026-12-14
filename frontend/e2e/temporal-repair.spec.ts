import { test, expect, type Page } from "@playwright/test";
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { setup, openConversation, selectDocuments } from "./support/research";

const question = "What is the currently applicable employee annual leave entitlement? Identify the policy version and effective date.";
const dir = resolve("../testing/manual-acceptance-asterfen/pdfs");
const files = readdirSync(dir).filter(f => f.endsWith(".pdf")).sort();

async function prepare(page: Page) {
  await setup(page);
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button",{name:"Upload Files",exact:true}).click();
  await (await chooser).setFiles(files.map(f => resolve(dir,f)));
  await expect(page.locator(".pill.completed")).toHaveCount(10,{timeout:180000});
  await openConversation(page);
  const ids = await selectDocuments(page,files);
  await page.locator(".researchOptions summary").click();
  return ids;
}

async function ask(page: Page, text: string, forced=false) {
  await page.getByLabel("Ask your documents").fill(text);
  if (forced) await page.getByRole("checkbox",{name:/Allow Gemini/}).check();
  const pending = page.waitForResponse(r => r.url().endsWith("/chat") && r.request().method()==="POST",{timeout:70000});
  const start = performance.now();
  await page.getByRole("button",{name:"Send question"}).click();
  if (forced) {
    await expect(page.getByLabel("Cloud approval")).toContainText("Allow Gemini");
    await page.getByRole("button",{name:"Approve research"}).click();
  } else {
    await expect(page.getByRole("button",{name:"Approve research"}).or(page.getByLabel("DocuMind answer").last())).toBeVisible({timeout:30000});
    await expect(page.getByRole("button",{name:"Approve research"})).toHaveCount(0);
  }
  const response = await pending;
  expect(response.ok()).toBeTruthy();
  const body = await response.json();
  const trace = body.execution_trace;
  console.log(text,Math.round(performance.now()-start),body.content,trace.status,trace.outcome,trace.provider_calls,trace.reported_tokens,trace.latency_ms,
    trace.events.map((e:{label:string,status:string})=>[e.label,e.status]));
  expect(response.request().postDataJSON().document_ids).toHaveLength(10);
  expect(body.citations.length).toBeGreaterThan(0);
  await expect(page.getByLabel("DocuMind answer").last()).toContainText("paid personal days");
  return body;
}

test.beforeEach(async ({baseURL})=>{
  test.skip(baseURL !== "http://127.0.0.1:43300","Isolated synthetic workspace only");
  test.setTimeout(300000);
});

test("Automatic uses declared dates on unedited uploads",async ({page})=>{
  await prepare(page);
  for (const [q,days,version,date] of [
    [question,"21","3.0","2026-07-01"],
    [question,"21","3.0","2026-07-01"],
    ["On 2025-11-22 how many paid personal days were available to eligible employees?","17","2.0","2025-04-01"],
    ["How many paid personal days did employees receive on 2024-08-15?","14","1.0","2024-01-01"],
  ]) {
    const body = await ask(page,q);
    expect(body.execution_trace.provider_calls).toEqual(0);
    expect(body.content).toContain(days+" paid personal days");
    expect(body.content).toContain("Version "+version);
    expect(body.content).toContain(date);
  }
});

test("forced Gemini receives grounded temporal evidence",async ({page})=>{
  test.skip(process.env.DOCUMIND_APPROVED_GEMINI !== "1","Requires explicit consent for this synthetic request");
  await prepare(page);
  await page.getByRole("combobox",{name:"Mode",exact:true}).selectOption("agent");
  await page.getByRole("combobox",{name:"Provider",exact:true}).selectOption("gemini");
  const body = await ask(page,question,true);
  expect(body.execution_trace.provider).toBe("gemini");
  expect(body.execution_trace.discovered).toBeGreaterThan(0);
  expect(body.execution_trace.status).toBe("complete");
  expect(body.content).toContain("21");
  expect(body.content).toMatch(/version 3/i);
  expect(body.content).toMatch(/2026-07-01|July 1, 2026|1 July 2026/i);
});

test("Agentic Research recovers from rejected IDs and keeps local citations after abstention", async ({page,request})=>{
  test.skip(process.env.DOCUMIND_RECOVERY_FIXTURE !== "1");
  expect(await (await request.get("http://127.0.0.1:48300/recovery-fixture")).json()).toEqual({offline:true});
  await prepare(page);
  await page.getByRole("combobox",{name:"Mode",exact:true}).selectOption("agent");
  await page.getByRole("combobox",{name:"Provider",exact:true}).selectOption("gemini");
  for (const [q,days] of [[question,"21"],["For those employees, how many paid personal days applied on 2025-06-07?","17"]]) {
    const body = await ask(page,q,true);
    expect(body.content).toContain(days+" paid personal days");
    expect(body.execution_trace.status).toBe("partial");
    expect(body.execution_trace.events).toEqual(expect.arrayContaining([
      expect.objectContaining({label:"get_document_versions",status:"error",detail:"invalid_argument"}),
      expect.objectContaining({label:"hybrid_search",status:"executed"}),
    ]));
    if(q !== question) expect(body.execution_trace.recent_questions).toBeGreaterThan(0);
  }
  const comparison = await ask(page,"Compare eligible employees' paid personal days across all policy versions.",true);
  expect(new Set(comparison.citations.map((c:{document_id:string})=>c.document_id)).size).toBeGreaterThan(1);
  expect(comparison.content).toContain("14 paid personal days");
  expect(comparison.content).toContain("17 paid personal days");
  expect(comparison.content).toContain("21 paid personal days");
});
