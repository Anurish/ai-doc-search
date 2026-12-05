import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("register, sign in again, and open the document and chat views", async ({ page }) => {
  const email = process.env.DOCUMIND_SMOKE_EMAIL ?? 'phase1-' + randomUUID() + '@example.com';
  const password = randomUUID();

  await page.goto("/register");
  await page.getByLabel("Full name").fill("DocuMind smoke test");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  const registration = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/auth/register",
  );
  await page.getByRole("button", { name: "Create account" }).click();
  expect((await registration).status()).toBe(201);
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByRole("navigation", { name: "Workspace navigation" })).toBeVisible();

  await page.getByTitle("Sign out").click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  const login = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/auth/session",
  );
  await page.getByRole("button", { name: "Sign in" }).click();
  expect((await login).status()).toBe(200);
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByText(email)).toBeVisible();
  await page.reload();
  await expect(page.getByText(email)).toBeVisible();

  await expect(page.getByRole("button", { name: "Documents" })).toHaveAttribute("aria-pressed", "true");
  const chat = page.getByRole("button", { name: "AI Assistant" });
  await chat.click();
  await expect(chat).toHaveAttribute("aria-pressed", "true");
  await page.getByTitle("Sign out").click();
  await expect(page).toHaveURL(/\/login$/);
});
