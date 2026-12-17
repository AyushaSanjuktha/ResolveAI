import { expect, test } from "@playwright/test";
import { authenticate, login, register, uniqueCredentials } from "./fixtures";

test.describe("authentication", () => {
  test("protected routes redirect to login when signed out", async ({ page }) => {
    await page.goto("/tickets");
    await expect(page).toHaveURL(/\/login$/);
    await page.goto("/copilot");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("login page rejects invalid credentials", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill("nobody@resolveai.test");
    await page.getByLabel("Password").fill("WrongPassword!1");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page.getByRole("alert")).toContainText(/invalid|password|credentials/i);
  });

  test("registration form enforces password rules", async ({ page }) => {
    await page.goto("/register");
    await page.getByLabel("Full name").fill("Weak Password");
    await page.getByLabel("Email").fill(`weak-${Date.now()}@resolveai.test`);
    await page.getByLabel("Password", { exact: true }).fill("short");
    await page.getByLabel("Confirm password").fill("short");
    await page.getByRole("button", { name: "Create account" }).click();
    await expect(page.getByRole("alert").first()).toContainText(/8 characters/i);
  });

  test("a user can register, sign in, and sign out", async ({ page }) => {
    const credentials = uniqueCredentials();
    await register(page, credentials);
    await login(page, credentials);

    await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
    await expect(page.getByText(credentials.fullName).first()).toBeVisible();

    await page.getByRole("button", { name: "Logout" }).click();
    await expect(page).toHaveURL(/\/login$/);

    // After logout the protected route is blocked again.
    await page.goto("/tickets");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("session persists across a page reload", async ({ page }) => {
    const credentials = await authenticate(page);
    await page.reload();
    await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
    await expect(page.getByText(credentials.email)).toBeVisible();
  });
});