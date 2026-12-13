import { expect, test } from "../support/clientAddress";

test("the public work details", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ作者として始める" }).click();
  await expect(page).toHaveURL(/\/my\/works\/\d+\/episodes\/\d+\/edit$/);
  const readerWork = new URL(page.url()).pathname.split("/episodes/")[0].replace(/^\/my/, "");
  await page.goto(readerWork);

  const main = page.getByRole("main");
  const mobile = page.viewportSize()!.width <= 767;
  if (mobile) {
    await main.getByRole("button", { name: "詳細" }).click();
  }
  const details = main.getByRole("region", { name: "詳細" });
  await expect(details).toBeVisible();

  if (mobile) {
    await expect(main).toHaveScreenshot("public-work-detail.png", { mask: [main.getByTestId("work-author")] });
  } else {
    await expect(details.locator("dl")).toHaveScreenshot("public-work-detail.png");
  }
});
