import { expect, test } from "@playwright/test";
import { authenticate } from "./fixtures";

test.describe("knowledge base", () => {
  test("documents, filters and search render", async ({ page }) => {
    await authenticate(page);
    await page.goto("/knowledge");

    // Documents load from the API; either a table or the empty state appears.
    await expect(
      page.getByRole("heading", { name: "Documents" }).or(page.getByText("No documents")),
    ).toBeVisible();

    await page.getByLabel("Search the knowledge base").fill("casual leave");
    await expect(page.getByRole("heading", { name: "Knowledge search" })).toBeVisible();
    // Either results with a document title, or the explicit no-match state.
    await expect(
      page.getByText(/Policy|Handbook|Guide|tickets/).first().or(page.getByText("No matches")),
    ).toBeVisible({ timeout: 30_000 });
  });

  test("upload requires a supported file type", async ({ page }) => {
    await authenticate(page);
    await page.goto("/knowledge");

    // Non-staff users get no upload control.
    const uploadButton = page.getByRole("button", { name: "Upload documents" });
    if (await uploadButton.count()) {
      await uploadButton.click();
      await page.setInputFiles('input[type="file"]', {
        name: "malware.exe",
        mimeType: "application/octet-stream",
        buffer: Buffer.from("MZ"),
      });
      await expect(page.getByText(/unsupported file type/i)).toBeVisible({ timeout: 15_000 });
    }
  });
});