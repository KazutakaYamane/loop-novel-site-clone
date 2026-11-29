import { expect, test } from "../support/clientAddress";

// 話ページをキャッシュから描くようにした後(docs/adr/0035)の、見出しと話の移動。
// 中身が変わらないシードの作品(夢十夜)の途中の話を撮る
test("the heading and navigation of a seeded episode read through the page cache", async ({ page }) => {
  await page.goto("/works/2");
  await expect(page.getByRole("heading", { level: 1, name: "夢十夜" })).toBeVisible();
  await page.getByRole("navigation", { name: "目次" }).getByRole("link", { name: "第二夜", exact: true }).click();

  const main = page.getByRole("main");
  const heading = main.locator("header", { has: page.getByRole("heading", { level: 1, name: "第二夜" }) });
  await expect(heading).toBeVisible();
  await expect(heading).toHaveScreenshot("episode-perf-heading.png");
  const navigation = main.getByRole("navigation", { name: "エピソードの移動" });
  await expect(navigation.getByRole("link", { name: "次の話" })).toBeVisible();
  await expect(navigation).toHaveScreenshot("episode-perf-navigation.png");
});
