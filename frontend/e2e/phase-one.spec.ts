import { randomUUID } from "node:crypto";
import { expect, test } from "@playwright/test";

test("register, sign in again, and open the document and chat views", async ({ page }) => {
  const email = process.env.DOCUMIND_SMOKE_EMAIL ?? 'phase1-' + randomUUID() + '@example.com';
  const password = randomUUID();

  await page.goto("/register");
  await page.getByLabel("Full name").fill("DocuMind smoke test");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  const registration = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/auth/register",
  );
  await page.getByRole("button", { name: "Create account" }).click();
  expect((await registration).status()).toBe(201);
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByRole("navigation", { name: "Workspace navigation" })).toBeVisible();

  await page.getByTitle("Sign out").click();
  await expect(page).toHaveURL(/\/login$/);
  const signIn = page.getByRole("button", { name: "Sign in", exact: true });
  const loginForm = page.locator("form").filter({ has: signIn });
  await loginForm.getByLabel("Email").fill(email);
  await loginForm.getByLabel("Password", { exact: true }).fill(password);
  const login = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/auth/session",
  );
  await signIn.click();
  expect((await login).status()).toBe(200);
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByText(email)).toBeVisible();
  await page.reload();
  await expect(page.getByText(email)).toBeVisible();

  await page.getByPlaceholder("Organization name").fill("Sign-in verification");
  await page.getByPlaceholder("organization-slug").fill("signin-" + randomUUID());
  await page.getByRole("button", { name: "Create organization" }).click();
  await page.getByPlaceholder("Workspace name").fill("Empty library");
  await page.getByPlaceholder("workspace-slug").fill("empty");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByText(/No documents yet/)).toBeVisible();

  await expect(page.getByRole("button", { name: "Documents", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { name: "Documents", exact: true })).toBeVisible();
  const chat = page.getByRole("button", { name: "AI Assistant" });
  await chat.click();
  await expect(chat).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { name: "AI Assistant" })).toBeVisible();
  await page.getByTitle("Sign out").click();
  await expect(page).toHaveURL(/\/login$/);
});
