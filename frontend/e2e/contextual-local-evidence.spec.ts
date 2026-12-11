import { resolve } from "node:path";
import { expect, test } from "@playwright/test";
import { openConversation, selectDocuments, setup, submit, upload } from "./support/research";

const cedarworks = "Cedarworks-Company-Policy.pdf";

test("Automatic retains dependent exclusions, conditions, and deadlines in Cedarworks", async ({ page }) => {
  test.setTimeout(240_000);
  await setup(page);
  await page.locator('input[type="file"]').setInputFiles(resolve("..", "samples", cedarworks));
  await page.getByRole("button", { name: "Upload", exact: true }).click();
  await expect(page.locator(".documentRow").filter({ hasText: cedarworks })
    .getByText("completed", { exact: true })).toBeVisible({ timeout: 180_000 });
  await openConversation(page);
  const documentIds = await selectDocuments(page, [cedarworks]);

  const cases = [
    {
      question: "Are alcoholic beverages covered under the company's business travel meal allowance?",
      required: ["$60 per day", "Alcohol is excluded"],
      forbidden: ["manager must approve all overnight business trips"],
    },
    {
      question: "What are the daily meal reimbursement limit, receipt requirement and expense submission deadline?",
      required: ["$60 per day", "itemized receipt", "$25 or more", "15 calendar days"],
      forbidden: ["equipment purchases"],
    },
    {
      question: "What happens to unused annual leave days and unused professional training funds at the end of the year?",
      required: ["five unused days", "March 31", "Unused funds do not carry over"],
    },
    {
      question: "What restrictions apply to newly hired employees who want to work remotely?",
      required: ["first 10 business days", "onsite", "unless HR approves an exception"],
    },
    {
      question: "What is the annual professional training budget?",
      required: ["$750 annual budget", "approved training and exams", "Page 2"],
    },
  ];

  for (const item of cases) {
    const result = await submit(page, item.question, documentIds);
    expect(result.body.execution_trace).toMatchObject({ mode: "basic", provider: null, retrieval: ["hybrid"] });
    const answer = result.answer.locator(".answerText");
    const actual = await answer.innerText();
    console.log(`BROWSER ANSWER: ${item.question}\n${actual}`);
    for (const expected of item.required) await expect(answer).toContainText(expected);
    for (const unwanted of item.forbidden ?? []) await expect(answer).not.toContainText(unwanted);
    expect(actual.length).toBeLessThan(900);
    const citation = answer.locator("a").first();
    await expect(citation).toBeVisible();
    await citation.click();
    await expect(result.answer.locator(".sourceExcerpt[open]")).toContainText(item.required[0]);
  }
});

test("Automatic keeps short rules with exclusions and dependent deadlines in unfamiliar files", async ({ page }) => {
  test.setTimeout(180_000);
  await setup(page);
  const fixtureName = "Northstar-Field-Guide.txt";
  await upload(page, fixtureName, [
    "Northstar Field Guide",
    "1. Daily travel meals",
    "Meals are reimbursed up to $42 per day. Alcohol is excluded.",
    "Submit an itemized receipt for a single expense of $30 or more. Claims are due within 12 calendar days after travel ends.",
    "2. Lab access leave",
    "Employees may carry forward up to three unused lab access days. The rollover expires on October 15.",
    "3. New staff remote work",
    "New staff may work from home after 20 working days. During the first 20 working days, staff must remain onsite unless People Operations approves an exception in writing.",
    "4. Unrelated approvals",
    "A manager must approve international hotel bookings before reservation.",
  ].join("\n"));
  await openConversation(page);
  const documentIds = await selectDocuments(page, [fixtureName]);
  const cases = [
    ["Are alcoholic drinks reimbursed with Northstar travel meals?", ["$42 per day", "Alcohol is excluded"], ["hotel bookings"]],
    ["What receipt and filing time limits apply to meals?", ["itemized receipt", "$30 or more", "12 calendar days"], ["hotel bookings"]],
    ["How many lab access days can roll forward, and when does the rollover end?", ["three unused lab access days", "October 15"], ["hotel bookings"]],
    ["Can recently hired staff work remotely before completing 20 days?", ["first 20 working days", "remain onsite", "approves an exception in writing"], ["hotel bookings"]],
  ] as const;
  for (const [question, required, forbidden] of cases) {
    const result = await submit(page, question, documentIds);
    expect(result.body.execution_trace).toMatchObject({ mode: "basic", provider: null });
    const answer = result.answer.locator(".answerText");
    const actual = await answer.innerText();
    console.log(`BROWSER ANSWER: ${question}\n${actual}`);
    for (const expected of required) await expect(answer).toContainText(expected);
    for (const unwanted of forbidden) await expect(answer).not.toContainText(unwanted);
    expect(actual.length).toBeLessThan(900);
  }
});
