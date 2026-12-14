import { test, expect } from "@playwright/test";
import { readdirSync } from "node:fs";
import { resolve } from "node:path";
import { setup, openConversation, selectDocuments } from "./support/research";

const questions = [
  "What was the employee annual leave entitlement on March 31, 2025, and how did it change on April 1, 2025?",
  "What approvals are required for field deployment, and which other policies govern these approvals?",
  "Explain the complete approval and reimbursement process for field deployment, including applicable exceptions and conflicting reimbursement limits.",
  "Critically evaluate all three versions of the employee time policy. Identify significant changes, operational risks and practical recommendations. Distinguish documented facts from your inferences.",
  "On 2024-09-18 and 2026-08-20 how many paid personal days did employees receive?",
  "How many paid personal days did employees receive from 2024-09-18 through 2026-08-20?",
  "Which authorizations govern field deployment and how are travel costs reimbursed when the rules disagree?",
];

test("isolated automatic acceptance and temporal paraphrases",async ({page,request,baseURL})=>{
  const live = process.env.DOCUMIND_APPROVED_ACCEPTANCE === "gemini";
  test.skip(baseURL !== "http://127.0.0.1:43300" || (!live && !process.env.DOCUMIND_GRAPH_FIXTURE));
  test.setTimeout(420000);
  if (!live) expect(await (await request.get("http://127.0.0.1:48300/graph-test-only")).json()).toEqual({offline:true});
  const dir = resolve("../testing/manual-acceptance-asterfen/pdfs");
  const files = readdirSync(dir).filter(f=>f.endsWith(".pdf")).sort();
  await setup(page);
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button",{name:"Upload Files",exact:true}).click();
  await (await chooser).setFiles(files.map(f=>resolve(dir,f)));
  await expect(page.locator(".pill.completed")).toHaveCount(10,{timeout:180000});
  await openConversation(page);
  await selectDocuments(page,files);
  for (const [i,q] of questions.entries()) {
    if (live && ![1,2,3].includes(i)) continue;
    if (i) await page.getByRole("button",{name:"+ New conversation",exact:true}).click();
    await expect(page.locator(".scopePicker summary")).toContainText("All workspace documents (10)");
    await page.getByLabel("Ask your documents").fill(q);
    const pending = page.waitForResponse(r=>r.url().endsWith("/chat") && r.request().method()==="POST",{timeout:90000});
    const start=performance.now();
    await page.getByRole("button",{name:"Send question"}).click();
    const approval=page.getByLabel("Cloud approval");
    await expect(approval.or(page.getByLabel("DocuMind answer").last())).toBeVisible({timeout:30000});
    if (await approval.isVisible()) {
      await expect(approval).toContainText("Allow Gemini");
      expect.soft([1,2,3,6]).toContain(i);
      await approval.getByText("Approve research").click();
    } else {
      expect.soft([0,4,5]).toContain(i);
    }
    const response=await pending;
    expect(response.ok()).toBeTruthy();
    const b=await response.json();
    const t=b.execution_trace;
    console.log(JSON.stringify({i,ms:Math.round(performance.now()-start),answer:b.content,provider:t.provider,calls:t.provider_calls,tokens:t.reported_tokens,latency:t.latency_ms,outcome:t.outcome,
      events:t.events.map((e:{label:string,status:string,discovered:number,graph_paths:string[][]})=>[e.label,e.status,e.discovered,e.graph_paths]),
      sources:b.citations.map((c:{document_name:string,page_number:number})=>[c.document_name,c.page_number])}));
    expect(response.request().postDataJSON().document_ids).toHaveLength(10);
    if ([0,4,5].includes(i)) {
      expect.soft(t.provider_calls).toBe(0);
      const days=i===0?[14,17]:i===4?[14,21]:[14,17,21];
      for(const day of days) expect.soft(b.content).toContain(day+" paid personal days");
      expect.soft(b.content).not.toContain("2032");
      if(i===0) expect.soft(b.content).not.toContain("Version 3.0");
      if(i===4) expect.soft(b.content).not.toContain("Version 2.0");
    } else {
      expect.soft(t.provider).toBe("gemini");
      if(live) {
        expect(t.provider_calls).toBeLessThanOrEqual(6);
        expect(t.status).not.toBe("blocked");
      } else {
        expect.soft(t.status).toBe("partial");
        expect.soft(t.discovered).toBeGreaterThan(0);
      }
    }
  }
});
