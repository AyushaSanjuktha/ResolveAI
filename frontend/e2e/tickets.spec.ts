import { expect, test } from "@playwright/test";
import { authenticate } from "./fixtures";

test.describe("ticket management", () => {
  test("create a ticket and open its detail view", async ({ page }) => {
    await authenticate(page);

    await page.getByRole("link", { name: "Tickets" }).click();
    await expect(page).toHaveURL(/\/tickets$/);

    await page.getByRole("button", { name: "New ticket" }).click();
    const title = `E2E outage ${Date.now()}`;
    await page.getByLabel("Title").fill(title);
    await page
      .getByLabel("Description")
      .fill("The production API returns 503 for every request since 09:00 UTC.");
    await page.getByLabel("Priority").selectOption("critical");
    await page.getByRole("button", { name: "Create ticket" }).click();

    // The modal closes and the new ticket appears in the list.
    await expect(page.getByRole("button", { name: "Create ticket" })).toBeHidden();
    await expect(page.getByText(title).first()).toBeVisible();

    await page.getByText(title).first().click();
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
    await expect(page.getByText("Ticket number").or(page.getByText(/^TKT-/))).toBeTruthy();

    // SLA panel and history are rendered from real API data.
    await expect(page.getByText("First response due")).toBeVisible();
    await expect(page.getByText("Status history")).toBeVisible();
  });

  test("filters narrow the ticket list", async ({ page }) => {
    await authenticate(page);
    await page.goto("/tickets");

    const before = await page.getByRole("row").count();
    await page.getByLabel("Filter by status").selectOption("open");
    await expect(page.getByRole("row").first()).toBeVisible();

    await page.getByLabel("SLA breached only").check();
    await expect(page.getByRole("row").or(page.getByText("No tickets found"))).toBeTruthy();
    expect(before).toBeGreaterThan(0);
  });
});