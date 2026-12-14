import { expect, test } from "@playwright/test";
import { resolve } from "node:path";
import { setup, openConversation, selectDocuments } from "./support/research";

test("dated Automatic cold and warm local responses", async ({page,baseURL}) => {
  test.skip(baseURL !== "http://127.0.0.1:43300", "Isolated benchmark only");
  test.setTimeout(180000);
  await setup(page);
  const name = "01-employee-time-v1.pdf";
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button",{name:"Upload Files",exact:true}).click();
  await (await chooser).setFiles(resolve("../testing/manual-acceptance-asterfen/pdfs",name));
  await expect(page.locator(".pill.completed")).toHaveCount(1,{timeout:90000});
  await page.locator(".filename").filter({hasText:name}).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Valid from").fill("2024-01-01");
  await dialog.getByLabel("Valid to").fill("2025-04-01");
  await dialog.getByLabel("Metadata verified").check();
  await dialog.getByRole("button",{name:"Save policy metadata"}).click();
  await expect(dialog.getByText("Policy metadata saved.")).toBeVisible();
  await dialog.getByRole("button",{name:"Close",exact:true}).click();
  await openConversation(page);
  const [id] = await selectDocuments(page,[name]);
  for (let i=0;i<4;i++) {
    await page.getByLabel("Ask your documents").fill("How many paid personal days did eligible employees receive on 2025-03-31?");
    const pending = page.waitForResponse(r=>r.url().endsWith("/chat") && r.request().method()==="POST",{timeout:45000});
    const start = performance.now();
    await page.getByRole("button",{name:"Send question"}).click();
    const body = await (await pending).json();
    console.log(i,Math.round(performance.now()-start),body.execution_trace?.stage_ms);
    expect(body.content).toContain("14 paid personal days");
    expect(body.execution_trace.provider_calls).toBe(0);
    expect(body.citations.length).toBeGreaterThan(0);
    expect(body.citations.every((c:{document_id:string})=>c.document_id===id)).toBeTruthy();
  }
});
