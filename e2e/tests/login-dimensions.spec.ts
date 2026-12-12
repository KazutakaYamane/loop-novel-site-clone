import { expect, test } from "@playwright/test";

for (const viewport of [{ width: 1280, height: 800 }, { width: 412, height: 915 }]) {
  test(`login logo measures 231 × 49 CSS pixels at ${viewport.width}px`, { tag: "@AC-F10-1" }, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto("/login");

    const logo = page.getByRole("main").locator('img');
    await expect(logo).toBeVisible();
    expect(await logo.boundingBox()).toMatchObject({ width: 231, height: 49 });
    const margins = await logo.evaluate(horizontalMargins);
    expect(Math.max(margins.left, margins.right)).toBeLessThanOrEqual(2);
  });
}

async function horizontalMargins(image: HTMLImageElement) {
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = image.width;
  canvas.height = image.height;
  const context = canvas.getContext("2d")!;
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
  let left = canvas.width;
  let right = canvas.width;
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] < 128) continue;
    const x = (i / 4) % canvas.width;
    left = Math.min(left, x);
    right = Math.min(right, canvas.width - 1 - x);
  }
  return { left, right };
}
