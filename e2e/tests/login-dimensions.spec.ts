import { expect, test } from "@playwright/test";

for (const viewport of [{ width: 1280, height: 800 }, { width: 412, height: 915 }]) {
  test(`login logo measures 231 × 49 CSS pixels at ${viewport.width}px`, { tag: "@AC-F10-1" }, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto("/login");

    const logo = page.getByRole("main").locator('img[src="/images/logo.svg"]');
    await expect(logo).toBeVisible();
    expect(await logo.boundingBox()).toMatchObject({ width: 231, height: 49 });
  });
}
