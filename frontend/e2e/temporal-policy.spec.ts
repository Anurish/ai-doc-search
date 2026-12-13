import { expect, test } from "@playwright/test";
import { openConversation, selectDocuments, setup, submit, upload } from "./support/research";

test("edits an existing policy and searches both sides of the effective date boundary", async ({ page }) => {
  test.setTimeout(150_000);
  await setup(page);
  await upload(page, "Hangar procedure 3.txt", "Hangar inspection\nVersion: 3\nValid from: 2030-01-01\nValid to: 2031-01-01\nInspect the hangar lighting at 06:00.");
  await upload(page, "Hangar procedure 4.txt", "Hangar inspection\nVersion: 4\nValid from: 2031-01-01\nInspect the hangar lighting at 08:00.");
  await upload(page, "Hangar undated notice.txt", "Inspect the hangar lighting at 04:00.");

  await page.locator(".filename").filter({ hasText: "Hangar procedure 3.txt" }).click();
  await expect(page.getByLabel("Valid to (exclusive)")).toHaveValue("2031-01-01");
  await page.getByRole("button", { name: "Create family ID" }).click();
  const family = await page.getByLabel("Document family ID").inputValue();
  await page.getByLabel("Metadata verified").check();
  await page.getByRole("button", { name: "Save policy metadata" }).click();
  await expect(page.getByText("Policy metadata saved.")).toBeVisible();

  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.locator(".filename").filter({ hasText: "Hangar procedure 4.txt" }).click();
  await page.getByLabel("Document family ID").fill(family);
  await page.getByLabel("Supersedes").selectOption({ label: "Hangar procedure 3.txt" });
  await page.getByLabel("Confirmed open-ended").check();
  await page.getByLabel("Policy status").selectOption("published");
  await page.getByLabel("Metadata verified").check();
  await page.getByRole("button", { name: "Save policy metadata" }).click();
  await expect(page.getByText("Policy metadata saved.")).toBeVisible();

  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.getByRole("button", { name: "Search contents" }).click();
  const search = page.getByRole("region", { name: "Local document search" });
  const results = search.getByLabel("Local search results");
  await search.getByLabel("Local search query").fill("When do we inspect the hangar lighting?");
  await search.getByLabel("Effective on").fill("2030-12-31");
  await search.getByRole("button", { name: "Search locally" }).click();
  await expect(results).toContainText("06:00");
  await expect(results).toContainText("Version 3");
  await expect(results).not.toContainText("08:00");
  await expect(results).not.toContainText("04:00");

  await search.getByLabel("Effective on").fill("2031-01-01");
  await search.getByRole("button", { name: "Search locally" }).click();
  await expect(results).toContainText("08:00");
  await expect(results).toContainText("Version 4");
  await expect(results).not.toContainText("06:00");
  await expect(results).not.toContainText("04:00");

  await search.getByLabel("Effective on").fill("2029-12-31");
  await search.getByRole("button", { name: "Search locally" }).click();
  await expect(search.getByText("No passages with known validity on that date.")).toBeVisible();

  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.locator(".filename").filter({ hasText: "Hangar procedure 3.txt" }).click();
  await page.getByLabel("Valid to (exclusive)").fill("2031-02-01");
  await page.getByRole("button", { name: "Save policy metadata" }).click();
  await expect(page.getByText("Policy metadata saved.")).toBeVisible();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await page.getByRole("button", { name: "Search contents" }).click();
  await search.getByLabel("Local search query").fill("When do we inspect the hangar lighting?");
  await search.getByLabel("Effective on").fill("2031-01-01");
  await search.getByRole("button", { name: "Search locally" }).click();
  await expect(results).toContainText("06:00");
  await expect(results).toContainText("08:00");
  await expect(results).not.toContainText("04:00");

  await page.getByRole("button", { name: "Close", exact: true }).click();
  await openConversation(page);
  const documentIds = await selectDocuments(page, ["Hangar procedure 3.txt", "Hangar procedure 4.txt", "Hangar undated notice.txt"]);
  await page.locator(".researchOptions summary").click();
  await expect(page.getByLabel("Mode")).toHaveValue("auto");
  await page.getByLabel("Policy effective on").fill("2030-12-31");
  const chat = await submit(page, "When do we inspect the hangar lighting?", documentIds);
  expect(chat.body.execution_trace).toMatchObject({ mode: "basic", provider: null, provider_calls: 0 });
  await expect(chat.answer.locator(".answerText")).toContainText("06:00");
  await expect(chat.answer.locator(".answerText")).not.toContainText("08:00");
  await expect(chat.answer.locator(".executionDetails")).toContainText("Effective on 2030-12-31");
  await expect(chat.answer.locator(".executionDetails")).toContainText("Versions 3");

  await page.getByLabel("Mode").selectOption("basic");
  await page.getByLabel("Policy effective on").fill("2031-01-01");
  const overlap = await submit(page, "When do we inspect the hangar lighting?", documentIds);
  expect(overlap.body.execution_trace).toMatchObject({ mode: "basic", status: "partial", provider_calls: 0 });
  await expect(overlap.answer).toContainText("Selected policy versions overlap on this date.");
});
