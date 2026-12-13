import { expect, test } from "../support/clientAddress";

test("published episode editor", { tag: "@AC-F9174-1" }, async ({ page }) => {
  const size = page.viewportSize();
  if (size) {
    await page.setViewportSize({ width: size.width, height: 3000 });
  }
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ作者として始める" }).click();
  await expect(page).toHaveURL(/\/my\/works\/\d+\/episodes\/\d+\/edit$/);
  const editor = page.url();
  await page.getByRole("button", { name: "公開する" }).click();
  await expect(page).toHaveURL(/\/my\/works\/\d+$/);
  await page.goto(editor);
  await expect(page.getByRole("button", { name: "更新する" })).toBeEnabled();
  await expect(page.getByRole("form", { name: "エピソードの執筆" })).toHaveScreenshot("published-episode-editor.png");

  const update = page.getByRole("button", { name: "更新する" });
  await update.click();
  const status = page.getByRole("status");
  await expect(status).toHaveText("エピソードを更新しました。");
  const withdraw = page.getByRole("button", { name: "下書きに戻す" });
  const notice = await status.boundingBox();
  const button = await withdraw.boundingBox();
  if (!notice || !button) {
    throw new Error("更新の案内と取り下げボタンが表示されていません");
  }
  expect(notice.x + notice.width <= button.x || notice.y + notice.height <= button.y).toBe(true);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});
