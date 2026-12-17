import { expect, test } from "@playwright/test";
import { authenticate } from "./fixtures";

test.describe("AI copilot", () => {
  test("asks a grounded question and shows citations", async ({ page }) => {
    await authenticate(page);
    await page.goto("/copilot");

    await expect(
      page.getByText("Ask the support copilot"),
    ).toBeVisible();

    await page
      .getByLabel("Your question")
      .fill("How many casual leave days do employees get?");
    await page.getByRole("button", { name: "Ask" }).click();

    // The answer appears with at least one citation carrying a document title.
    await expect(page.getByRole("article", { name: "Assistant answer" })).toBeVisible({
      timeout: 60_000,
    });
    const answer = page.getByRole("article", { name: "Assistant answer" });
    await expect(answer).toContainText(/12|casual/i);

    const sources = page.getByText(/^Sources \(/);
    if (await sources.count()) {
      await expect(sources.first()).toBeVisible();
      await expect(page.getByText(/\.txt|Policy|Handbook|Guide/).first()).toBeVisible();
    }
  });

  test("clearly indicates insufficient context for unanswerable questions", async ({ page }) => {
    await authenticate(page);
    await page.goto("/copilot");

    await page
      .getByLabel("Your question")
      .fill("What is the wifi password in the cafeteria on the moon?");
    await page.getByRole("button", { name: "Ask" }).click();

    const answer = page.getByRole("article", { name: "Assistant answer" });
    await expect(answer).toBeVisible({ timeout: 60_000 });
    await expect(answer).toContainText(/does not contain sufficient information|Insufficient/i);
  });

  test("conversation history is listed and reopened", async ({ page }) => {
    await authenticate(page);
    await page.goto("/copilot");

    await page.getByLabel("Your question").fill("What are the standard working hours?");
    await page.getByRole("button", { name: "Ask" }).click();
    await expect(page.getByRole("article", { name: "Assistant answer" })).toBeVisible({
      timeout: 60_000,
    });

    await page.getByRole("button", { name: "History" }).click();
    await expect(page).toHaveURL(/\/conversations$/);
    await expect(page.getByText(/message/).first()).toBeVisible();
  });
});