import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const api = process.env.DOCUMIND_AUTH_FIXTURE_URL;
const password = "Synthetic passphrase 23";
const updatedPassword = "Changed synthetic passphrase 45";

test.skip(!api, "Requires the isolated authentication browser fixture");
test.setTimeout(120_000);

async function signIn(page: Page, email: string, secret = password) {
  await page.goto("/login");
  const form = page.getByRole("form", { name: "Email sign in" });
  await form.getByLabel("Email", { exact: true }).fill(email);
  await form.getByLabel("Password", { exact: true }).fill(secret);
  await form.getByRole("button", { name: "Sign in", exact: true }).click();
}

async function register(page: Page, email: string) {
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Synthetic user");
  await page.getByLabel("Email", { exact: true }).fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  const response = page.waitForResponse((request) => new URL(request.url()).pathname === "/auth/register");
  await page.getByRole("button", { name: "Create account" }).click();
  expect((await response).status()).toBe(202);
  await expect(page.getByRole("heading", { name: "Check your email" })).toBeVisible();
}

async function mail(page: Page, email: string, subject: string) {
  const url = new URL("/__auth_test/mail", api);
  url.search = new URLSearchParams({ email, subject }).toString();
  await expect.poll(async () => (await page.request.get(url.href)).status()).toBe(200);
  const { link } = await (await page.request.get(url.href)).json();
  return String(link);
}

async function verify(page: Page, email: string) {
  const link = await mail(page, email, "Verify your email — DocuMind");
  await page.goto(link);
  await page.reload();
  const confirm = page.getByRole("button", { name: "Verify email", exact: true });
  await confirm.click();
  await expect(page.getByRole("main").getByRole("status")).toHaveText("Email verified successfully");
  await expect(page.getByRole("link", { name: "Sign In", exact: true })).toBeVisible();
  expect((await page.request.get(api + "/auth/me")).status()).toBe(401);
}

async function mockGoogle(page: Page, email: string, subject: string) {
  await page.route("https://accounts.google.com/o/oauth2/v2/auth?*", async (route) => {
    const parameters = new URL(route.request().url()).searchParams;
    expect(parameters.get("scope")).toBe("openid email");
    expect(parameters.get("code_challenge_method")).toBe("S256");
    expect(parameters.get("nonce")).toBeTruthy();
    const redirect = new URL("/__auth_test/authorize", api);
    redirect.search = new URLSearchParams({
      email, subject, state: parameters.get("state")!, nonce: parameters.get("nonce")!,
      challenge: parameters.get("code_challenge")!,
    }).toString();
    await route.fulfill({ status: 302, headers: { location: redirect.href } });
  });
}

test("email registration, verification, duplicate, recovery, profile, expiry and deletion", async ({ page, browser }) => {
  const email = `auth-test-${randomUUID()}@example.com`;
  await register(page, email);
  await register(page, email.toUpperCase());
  await signIn(page, email);
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("Verify your email before signing in");
  const firstVerification = await mail(page, email, "Verify your email — DocuMind");
  await page.getByRole("link", { name: "Verify email" }).click();
  const resend = page.getByRole("button", { name: "Resend verification email" });
  await page.locator("form").filter({ has: resend }).getByLabel("Email", { exact: true }).fill(email);
  await resend.click();
  await expect(page.getByRole("status")).toHaveText(/receive a verification link/);
  await expect.poll(() => mail(page, email, "Verify your email — DocuMind")).not.toBe(firstVerification);
  const verificationLink = await mail(page, email, "Verify your email — DocuMind");
  const verificationToken = new URLSearchParams(new URL(verificationLink).hash.slice(1)).get("token");
  expect((await page.request.post(api + "/auth/password/reset", {
    data: { token: verificationToken, password: updatedPassword },
  })).status()).toBe(400);
  await verify(page, email);
  await signIn(page, email, "Invalid synthetic password");
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("Invalid email or password");
  await signIn(page, email);
  await expect(page).toHaveURL(/\/app$/);
  await page.getByRole("link", { name: "Account settings" }).click();
  await page.getByLabel("Display name").fill("Updated synthetic name");
  await page.getByRole("button", { name: "Save profile" }).click();
  await expect(page.getByRole("status")).toHaveText("Profile updated.");
  await page.reload();
  await expect(page.getByLabel("Display name")).toHaveValue("Updated synthetic name");
  await page.getByLabel("Current password", { exact: true }).fill(password);
  await page.getByLabel("New password", { exact: true }).fill(updatedPassword);
  await page.getByLabel("Confirm new password", { exact: true }).fill(updatedPassword);
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByRole("status")).toHaveText(/Other sessions have been revoked/);
  const oldSession = await browser.newContext();
  const otherPage = await oldSession.newPage();
  await signIn(otherPage, email, updatedPassword);
  await expect(otherPage).toHaveURL(/\/app$/);
  await page.getByRole("link", { name: "Back to workspace" }).click();
  await page.getByTitle("Sign out").click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByRole("link", { name: "Forgot password?" }).click();
  const resetButton = page.getByRole("button", { name: "Send reset link" });
  await page.locator("form").filter({ has: resetButton }).getByLabel("Email", { exact: true }).fill(email);
  await resetButton.click();
  await expect(page.getByRole("status")).toHaveText(/receive a password reset link/);
  const reset = await mail(page, email, "Reset your DocuMind password");
  const resetToken = new URLSearchParams(new URL(reset).hash.slice(1)).get("token");
  expect((await page.request.post(api + "/auth/verification/confirm", {
    data: { token: resetToken, password: updatedPassword },
  })).status()).toBe(400);
  await page.goto(reset);
  await page.getByLabel("New password", { exact: true }).fill(password);
  await page.getByLabel("Confirm password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Save new password" }).click();
  await expect(page.getByRole("status")).toHaveText(/password has been reset/);
  expect((await otherPage.request.get(api + "/auth/me")).status()).toBe(401);
  await oldSession.close();
  await page.goto("/login");
  await page.goto(reset);
  await page.getByLabel("New password", { exact: true }).fill(updatedPassword);
  await page.getByLabel("Confirm password", { exact: true }).fill(updatedPassword);
  await page.getByRole("button", { name: "Save new password" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toHaveText(/invalid, expired, or already used/);
  await signIn(page, email);
  await expect(page).toHaveURL(/\/app$/);
  expect((await page.request.post(api + "/__auth_test/expire")).status()).toBe(204);
  await page.reload();
  await expect(page).toHaveURL(/\/login$/);
  await signIn(page, email);
  await expect(page).toHaveURL(/\/app$/);
  await page.getByRole("link", { name: "Account settings" }).click();
  await page.getByLabel("Password for account deletion", { exact: true }).fill(password);
  await page.getByLabel("Type DELETE to confirm").fill("DELETE");
  await page.getByRole("button", { name: "Delete account", exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  await signIn(page, email);
  await expect(page.getByRole("main").getByRole("alert")).toHaveText("Invalid email or password");
});

test("Google registration, return by subject, existing-account linking and workspace isolation", async ({ page, browser }) => {
  const email = `auth-test-${randomUUID()}@gmail.com`;
  const subject = randomUUID();
  await page.route("https://accounts.google.com/o/oauth2/v2/auth?*", async (route) => {
    const state = new URL(route.request().url()).searchParams.get("state")!;
    await route.fulfill({ status: 302, headers: {
      location: api + "/auth/google/callback?" + new URLSearchParams({ state, error: "access_denied" }),
    } });
  });
  await page.goto("/login");
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toHaveText(/Google sign-in was canceled/);
  expect((await page.request.get(api + "/auth/me")).status()).toBe(401);
  await page.unroute("https://accounts.google.com/o/oauth2/v2/auth?*");
  await mockGoogle(page, email, subject);
  await page.goto("/register");
  const callback = page.waitForResponse((response) => response.url().startsWith(api + "/auth/google/callback?"));
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page).toHaveURL(/\/app$/);
  const replay = await page.request.get((await callback).url(), { maxRedirects: 0 });
  expect(replay.headers().location).toContain("/login?google=restart");
  await page.reload();
  await expect(page.getByRole("heading", { name: "Personal workspace", exact: true })).toBeVisible();
  const firstUser = await (await page.request.get(api + "/auth/me")).json();
  const [org] = await (await page.request.get(api + "/organizations")).json();
  const [workspace] = await (await page.request.get(api + `/organizations/${org.id}/workspaces`)).json();
  await page.getByTitle("Sign out").click();
  await page.unroute("https://accounts.google.com/o/oauth2/v2/auth?*");
  const changedEmail = `auth-test-${randomUUID()}@gmail.com`;
  await mockGoogle(page, changedEmail, subject);
  await page.getByRole("button", { name: "Continue with Google" }).click();
  await expect(page).toHaveURL(/\/app$/);
  expect((await (await page.request.get(api + "/auth/me")).json()).id).toBe(firstUser.id);

  const context = await browser.newContext();
  const existing = await context.newPage();
  const localEmail = `auth-test-${randomUUID()}@gmail.com`;
  await register(existing, localEmail);
  await verify(existing, localEmail);
  await mockGoogle(existing, localEmail, randomUUID());
  await existing.goto("/login");
  await existing.getByRole("button", { name: "Continue with Google" }).click();
  await expect(existing.getByRole("main").getByRole("alert")).toHaveText(/link Google from account settings/);
  expect((await existing.request.get(api + "/auth/me")).status()).toBe(401);
  const passwordForm = existing.getByRole("form", { name: "Email sign in" });
  await passwordForm.getByLabel("Email", { exact: true }).fill(localEmail);
  await passwordForm.getByLabel("Password", { exact: true }).fill(password);
  await passwordForm.getByRole("button", { name: "Sign in and link Google" }).click();
  await expect(existing).toHaveURL(/\/account#google-sign-in$/);
  const before = await (await existing.request.get(api + "/auth/me")).json();
  expect((await existing.request.get(api + `/organizations/${org.id}/workspaces/${workspace.id}/documents`)).status()).toBe(403);
  await existing.getByLabel("Password for linking Google", { exact: true }).fill("Wrong password");
  await existing.getByRole("button", { name: "Link Google" }).click();
  await expect(existing.getByRole("main").getByRole("alert")).toHaveText("Current password is incorrect");
  await existing.unroute("https://accounts.google.com/o/oauth2/v2/auth?*");
  await mockGoogle(existing, `auth-test-${randomUUID()}@gmail.com`, randomUUID());
  await existing.getByLabel("Password for linking Google", { exact: true }).fill(password);
  await existing.getByRole("button", { name: "Link Google" }).click();
  await expect(existing.getByRole("main").getByRole("alert")).toHaveText(/Choose the Google account with the same email/);
  expect((await (await existing.request.get(api + "/auth/me")).json()).google_linked).toBe(false);
  await existing.unroute("https://accounts.google.com/o/oauth2/v2/auth?*");
  await mockGoogle(existing, localEmail, randomUUID());
  await existing.getByLabel("Password for linking Google", { exact: true }).fill(password);
  await existing.getByRole("button", { name: "Link Google" }).click();
  await expect(existing.getByRole("status")).toHaveText("Google was linked to your account.");
  await existing.getByRole("link", { name: "Back to workspace" }).click();
  await existing.getByTitle("Sign out").click();
  await existing.getByRole("button", { name: "Continue with Google" }).click();
  await expect(existing).toHaveURL(/\/app$/);
  expect((await (await existing.request.get(api + "/auth/me")).json())).toMatchObject({ id: before.id, google_linked: true });
  await context.close();

  await page.getByRole("link", { name: "Account settings" }).click();
  await page.getByRole("button", { name: "Email deletion confirmation" }).click();
  await expect(page.getByRole("status")).toHaveText(/Open the confirmation link/);
  await page.goto(await mail(page, email, "Confirm your DocuMind account deletion"));
  await page.getByLabel("Type DELETE to confirm").fill("DELETE");
  await page.getByRole("button", { name: "Delete account", exact: true }).click();
  await expect(page).toHaveURL(/\/login$/);
  expect((await page.request.get(api + "/auth/me")).status()).toBe(401);
});
