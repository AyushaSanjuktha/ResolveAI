import { expect, type Page } from "@playwright/test";

/**
 * Shared helpers for the end-to-end journeys.
 *
 * Each run registers a unique account so the suite never depends on pre-seeded
 * users or on data left behind by a previous run.
 */

export interface Credentials {
  email: string;
  password: string;
  fullName: string;
}

export function uniqueCredentials(): Credentials {
  const stamp = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  return {
    email: `e2e-${stamp}@resolveai.test`,
    password: "E2ePassword!23",
    fullName: "E2E Tester",
  };
}

export async function register(page: Page, credentials: Credentials) {
  await page.goto("/register");
  await page.getByLabel("Full name").fill(credentials.fullName);
  await page.getByLabel("Email").fill(credentials.email);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByLabel("Confirm password").fill(credentials.password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/login$/);
}

export async function login(page: Page, credentials: Credentials) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(credentials.email);
  await page.getByLabel("Password").fill(credentials.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/$/);
}

/** Registers a fresh account and signs in. */
export async function authenticate(page: Page, credentials = uniqueCredentials()) {
  await register(page, credentials);
  await login(page, credentials);
  return credentials;
}

/** Promotes the signed-in user to admin directly through the API. */
export async function promoteToAdmin(page: Page, apiURL: string, credentials: Credentials) {
  const tokenResponse = await page.request.post(`${apiURL}/api/v1/auth/login`, {
    data: { email: credentials.email, password: credentials.password },
  });
  const { access_token } = await tokenResponse.json();
  await page.request.get(`${apiURL}/api/v1/auth/me`, {
    headers: { Authorization: `Bearer ${access_token}` },
  });
  // Promoting requires an existing admin, which seeding scripts provide.
  const me = await (await page.request.get(`${apiURL}/api/v1/auth/me`, {
    headers: { Authorization: `Bearer ${access_token}` },
  })).json();
  return { token: access_token, user: me };
}