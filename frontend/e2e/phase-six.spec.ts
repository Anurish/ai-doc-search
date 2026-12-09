import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("keeps concurrent browser conversations separate", async ({ page, context }) => {
  test.setTimeout(90_000);
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Concurrent synthetic browser");
  await page.getByLabel("Email").fill(`concurrent-${randomUUID()}@example.com`);
  await page.getByLabel("Password").fill(randomUUID());
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/app$/, { timeout: 15_000 });
  await page.getByPlaceholder("Organization name").fill("Concurrent research");
  await page.getByPlaceholder("organization-slug").fill(`concurrent-${randomUUID()}`);
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByPlaceholder("Workspace name").fill("Parallel lab");
  await page.getByPlaceholder("workspace-slug").fill("parallel");
  const workspaceCreated = page.waitForResponse((response) =>
    response.url().endsWith("/workspaces") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Create workspace" }).click();
  const workspaceResponse = await workspaceCreated;
  expect(workspaceResponse.ok()).toBe(true);
  const { id } = await workspaceResponse.json();
  const root = `${workspaceResponse.url()}/${id}/conversations`;
  await expect(page.getByRole("heading", { name: "Parallel lab" })).toBeVisible();

  const second = await context.newPage();
  await second.goto("/app", { waitUntil: "domcontentloaded" });
  const questions = ["Independent synthetic red conversation", "Independent synthetic blue conversation"];
  const results = await Promise.all([page, second].map((tab, index) =>
    tab.evaluate(async ({ root, question }) => {
      const post = (url: string, payload: object) => fetch(url, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const created = await post(root, { title: question });
      if (!created.ok) throw new Error(`Conversation creation failed (${created.status})`);
      const { id } = await created.json();
      const answer = await post(`${root}/${id}/chat`, { question, mode: "basic", document_ids: [] });
      if (!answer.ok) throw new Error(`Chat failed (${answer.status})`);
      const history = await fetch(`${root}/${id}/messages`, { credentials: "include" });
      if (!history.ok) throw new Error(`History failed (${history.status})`);
      return { id, messages: await history.json() };
    }, { root, question: questions[index] })));
  expect(results[0].id).not.toBe(results[1].id);
  for (const [index, result] of results.entries()) {
    expect(result.messages).toHaveLength(2);
    expect(result.messages[0]).toMatchObject({ role: "user", content: questions[index] });
    expect(result.messages[1]).toMatchObject({ role: "assistant" });
  }
});
