import { randomUUID } from "node:crypto";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

test("ingest, preview and search selected files across a reload", async ({ page }) => {
  test.setTimeout(240_000);
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));
  page.on("response", (response) => {
    if (response.status() >= 500) failures.push(response.status() + " " + response.url());
  });
  page.on("console", (message) => {
    if (message.type() === "error" && !/status of (401|415)\b/.test(message.text())) {
      failures.push(message.text());
    }
  });
  page.on("requestfailed", (request) => {
    const error = request.failure()?.errorText;
    if (error !== "net::ERR_ABORTED") failures.push(error ?? request.url());
  });

  const id = randomUUID();
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Phase 2 browser");
  await page.getByLabel("Email").fill(`phase2-${id}@example.com`);
  const password = randomUUID();
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/app$/);
  await page.getByPlaceholder("Organization name").fill("Phase 2 browser");
  await page.getByPlaceholder("organization-slug").fill(`browser-${id}`);
  await page.getByRole("button", { name: "Create organization" }).click();
  await expect(page.getByPlaceholder("Workspace name")).toBeVisible();
  await page.getByPlaceholder("Workspace name").fill("Local library");
  await page.getByPlaceholder("workspace-slug").fill("library");
  await expect(page.getByRole("button", { name: "Create workspace" })).toBeEnabled();
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByRole("heading", { name: "Local library" })).toBeVisible();

  const picker = page.locator('input[type="file"]');
  for (const name of ["sample.pdf", "sample.docx", "sample.txt", "sample.csv"]) {
    await picker.setInputFiles(resolve("e2e/fixtures", name));
    const document = page.locator(".documentRow").filter({ hasText: name });
    await expect(document.getByText("completed", { exact: true })).toBeVisible({ timeout: 90_000 });
  }

  await page.getByRole("button", { name: "Search contents" }).click();
  const selector = page.getByLabel("Documents to search");
  const results = page.getByLabel("Local search results");
  await selector.selectOption([{ label: "sample.pdf" }]);
  await page.getByLabel("Local search query").fill("WATERMARK-891");
  await page.getByRole("button", { name: "Search locally" }).click();
  await expect(results.getByText("sample.pdf · Page 1", { exact: true })).toBeVisible();

  await selector.selectOption([{ label: "sample.docx" }]);
  await page.getByLabel("Local search query").fill("seal replacement");
  await page.getByRole("button", { name: "Search locally" }).click();
  const passage = results.getByRole("article").filter({ hasText: "Seal replacement requires" });
  await expect(passage.getByRole("heading", { name: "sample.docx · Maintenance" })).toBeVisible();
  await expect(results.getByText("sample.pdf")).toHaveCount(0);
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.locator(".filename").filter({ hasText: "sample.docx" }).click();
  const preview = page.getByLabel("Document preview");
  await expect(preview.getByRole("article").filter({ hasText: "TR-19" })
    .getByRole("heading", { name: "Maintenance" })).toBeVisible();

  await page.reload();
  await expect(page.locator(".documentRow")).toHaveCount(4);
  await page.getByRole("button", { name: "Search contents" }).click();
  await selector.selectOption([{ label: "sample.txt" }]);
  await page.getByLabel("Local search query").fill("ORIGAMI-517");
  await page.getByRole("button", { name: "Search locally" }).click();
  await expect(results.getByText("sample.txt", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.locator(".filename").filter({ hasText: "sample.txt" }).click();
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "Delete sample.txt" }).click();
  await expect(page.locator(".documentRow").filter({ hasText: "sample.txt" })).toHaveCount(0);
  await page.getByRole("button", { name: "Search contents" }).click();
  await expect(results.getByText("sample.txt")).toHaveCount(0);
  await page.getByRole("button", { name: "Close", exact: true }).click();

  await picker.setInputFiles({ name: "corrupt.pdf", mimeType: "application/pdf", buffer: Buffer.from("corrupt") });
  await expect(page.getByRole("alert").filter({ hasText: "File content does not match" })).toBeVisible();
  expect(failures).toEqual([]);
  await page.getByTitle("Sign out").click();
  await expect(page).toHaveURL(/\/login$/);
});
