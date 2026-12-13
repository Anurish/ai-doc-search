import { expect, test } from "@playwright/test";
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { randomUUID } from "node:crypto";
import { setup } from "./support/research";

test("Asterfen library, versions, local evidence, graph and workspace isolation", async ({ page }) => {
  test.setTimeout(480000);
  const dir = resolve("../testing/manual-acceptance-asterfen/pdfs");
  const files = readdirSync(dir).filter(name => name.endsWith(".pdf")).sort();
  expect(files).toHaveLength(10);
  const errors: string[] = [];
  page.on("pageerror", error => errors.push(error.message));
  if (process.env.STUDIO_CANDIDATE) {
    await page.route("http://127.0.0.1:3000/**", async route => {
      const url = route.request().url().replace("127.0.0.1:3000","127.0.0.1:3101");
      await route.continue({url});
    });
  }
  await page.route("**/chat", route => {
    if (route.request().method() === "POST" && route.request().postDataJSON().allow_cloud) {
      errors.push("Unexpected cloud request");
      return route.abort();
    }
    return route.continue();
  });
  const shot = (name:string) => page.screenshot({path:"../backups/ui-v3/screens/" + name + ".png",fullPage:!["versions","search","preview"].includes(name)});
  const click = (name:string) => page.getByRole("button",{name,exact:true}).click();
  const mobile = async (name:string) => {
    await page.setViewportSize({width:390,height:844});
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
    await shot(name);
    await page.setViewportSize({width:1440,height:960});
  };
  await page.setViewportSize({width:1440,height:960});
  await setup(page);
  await expect(page.getByText(/No documents yet/)).toBeVisible();
  await shot("empty");
  const transfer = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File(["invalid"],"invalid.pdf",{type:"application/pdf"}));
    return data;
  });
  await page.locator(".drop").dispatchEvent("drop",{dataTransfer:transfer});
  await expect(page.locator(".transfers").getByRole("alert")).toContainText("File content does not match");
  const retry = page.waitForResponse(r => r.request().method()==="POST" && r.url().endsWith("/documents"));
  await click("Retry");
  expect((await retry).status()).toBe(415);
  await shot("retry");
  await click("Dismiss uploads");
  await click("+ Manage workspaces");
  await shot("settings");
  await page.getByPlaceholder("Workspace name").fill("Asterfen");
  await page.getByPlaceholder("workspace-slug").fill("asterfen");
  await click("Create workspace");
  await expect(page.getByRole("heading",{name:"Asterfen"})).toBeVisible();
  const chooser = page.waitForEvent("filechooser");
  await click("Upload Files");
  await (await chooser).setFiles(files.map(file => resolve(dir,file)));
  await expect(page.locator("progress")).toHaveCount(10);
  await expect(page.locator("progress").first()).toHaveAttribute("value","100");
  await shot("upload");
  const rows = page.locator(".documentRow");
  await expect(rows).toHaveCount(10,{timeout:90000});
  await expect(page.locator(".pill.completed")).toHaveCount(10,{timeout:240000});
  for (const item of await page.locator("progress").all()) await expect(item).toHaveAttribute("value","100");
  await page.getByLabel("Search documents").fill("absent");
  await expect(rows).toHaveCount(0);
  await expect(page.getByText(/No files match/)).toBeVisible();
  await page.getByLabel("Search documents").clear();
  const family = randomUUID();
  const metadata = readFileSync(resolve(dir,"../manual-questions.md"),"utf8").split("\n").filter(line => /^\| \d\d \|/.test(line));
  expect(metadata).toHaveLength(10);
  for (const [i,name] of files.entries()) {
    const [, ,version,published,from,to] = metadata[i].split("|").map(v => v.trim());
    await page.locator(".filename").filter({hasText:name}).click();
    const dialog = page.getByRole("dialog");
    await expect(dialog.locator(".preview article").first()).toBeVisible();
    if (i === 0) {
      await click("Check graph connections");
      await expect(dialog.getByText(/verified connections found/)).toBeVisible();
      await shot("preview");
    }
    await dialog.getByLabel("Version",{exact:true}).fill(version);
    await dialog.getByLabel("Published on").fill(published);
    await dialog.getByLabel("Valid from").fill(from === "Unknown" ? "" : from);
    await dialog.getByLabel("Valid to").fill(to.startsWith("20") ? to : "");
    await dialog.getByLabel("Confirmed open-ended").setChecked(to === "Open-ended");
    await dialog.getByLabel("Policy status").selectOption(i<2 ? "superseded" : i===9 ? "unknown" : "published");
    if (i<3) {
      await dialog.getByLabel("Document family ID").fill(family);
      if (i) await dialog.getByLabel("Supersedes").selectOption({label:files[i-1]});
    }
    await dialog.getByLabel("Metadata verified").check();
    await click("Save policy metadata");
    await expect(dialog.getByText("Policy metadata saved.")).toBeVisible({timeout:15000});
    if (i===2) {
      await dialog.getByText("Version history (3)").click();
      await dialog.locator("summary").first().click();
      await dialog.evaluate(el => el.scrollTop = 0);
      await shot("versions");
    }
    await click("Close");
  }
  const docs = page.waitForResponse(r => r.url().endsWith("/documents") && r.request().method()==="GET");
  await page.reload();
  const response = await docs;
  const library: {id:string; workspace_id:string; original_filename:string}[] = await response.json();
  expect(library.map(d => d.original_filename).sort()).toEqual(files);
  expect(library.every(d => response.url().endsWith("/"+d.workspace_id+"/documents"))).toBeTruthy();
  await expect(rows).toHaveCount(10);
  await expect(page.locator(".pill").filter({hasText:"Indexing"})).toHaveCount(0,{timeout:90000});
  await shot("documents");
  await mobile("documents-mobile");
  await page.getByLabel("As of").fill("2025-03-31");
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText(files[0]);
  await page.getByLabel("As of").clear();
  await click("Search contents");
  await expect(page.getByLabel("Documents to search").locator("option")).toHaveCount(10);
  await page.getByLabel("Local search query").fill("paid personal days");
  await click("Search locally");
  await expect(page.locator("dialog article").first()).toBeVisible({timeout:30000});
  await shot("search");
  await click("Close");
  await click("Knowledge Graph");
  await page.getByLabel("Search relationships").fill("Field Deployment Procedure");
  await click("Explore");
  await expect(page.locator(".edge").first()).toBeVisible({timeout:30000});
  console.log("Graph relationships",await page.locator(".edge").count());
  await click("Zoom in");
  await page.locator(".edge").first().locator("button").first().click();
  await expect(page.locator("blockquote")).not.toBeEmpty();
  await shot("graph");
  await mobile("graph-mobile");
  await click("Documents");
  for (const name of files.slice(0,3)) await page.getByLabel("Select "+name,{exact:true}).check();
  await click("Ask AI (3)");
  await expect(page.getByLabel("Ask your documents")).toBeEnabled();
  await page.locator(".scopePicker summary").click();
  await expect(page.locator(".scopeOptions input")).toHaveCount(10);
  await expect(page.locator(".scopeOptions input:checked")).toHaveCount(3);
  await page.locator(".scopePicker summary").press("Escape");
  await page.locator(".researchOptions summary").click();
  await expect(page.getByRole("combobox",{name:"Mode",exact:true})).toHaveValue("auto");
  await page.getByRole("combobox",{name:"Mode",exact:true}).selectOption("basic");
  for (const date of ["2025-03-31","2026-07-01"]) {
    await page.getByLabel("Policy effective on").fill(date);
    await page.getByLabel("Ask your documents").fill("How many paid personal days did eligible employees receive on "+date+"?");
    const pending = page.waitForResponse(r => r.url().endsWith("/chat") && r.request().method()==="POST");
    await click("Send question");
    const result = await pending;
    expect(result.ok()).toBeTruthy();
    const body = await result.json();
    expect(result.request().postDataJSON().document_ids.sort()).toEqual(library.filter(d => files.slice(0,3).includes(d.original_filename)).map(d => d.id).sort());
    expect(body.execution_trace.provider_calls).toBe(0);
    console.log("Local",date,body.citations.length,body.content.slice(0,180));
    expect(body.content).toContain(date==="2025-03-31" ? "14 paid personal days" : "21 paid personal days");
    expect(body.citations.length).toBeGreaterThan(0);
    expect(body.citations.every((c:{document_id:string}) => library.find(d => d.id===c.document_id)?.original_filename === files[date==="2025-03-31"?0:2])).toBeTruthy();
  }
  await page.locator(".researchOptions summary").click();
  await page.locator(".sourceExcerpt summary").last().click();
  await shot("assistant");
  await mobile("assistant-mobile");
  await page.locator(".executionDetails summary").last().click();
  await shot("execution");
  await click("Documents");
  const workspace = page.getByRole("combobox",{name:"Workspace",exact:true});
  await workspace.selectOption({label:"Synthetic library"});
  await expect(page.getByText(/No documents yet/)).toBeVisible();
  await expect(rows).toHaveCount(0);
  await click("AI Assistant");
  await expect(page.locator(".scopeOptions input")).toHaveCount(0);
  await expect(page.locator(".chatMessage")).toHaveCount(0);
  await click("Documents");
  await workspace.selectOption({label:"Asterfen"});
  await expect(rows).toHaveCount(10);
  expect(errors).toEqual([]);
});
