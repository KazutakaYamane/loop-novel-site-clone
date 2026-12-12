import { expect, test } from "../support/clientAddress";

for (const { viewport, width } of [
  { viewport: 1280, width: 682 },
  { viewport: 412, width: 380 },
]) {
  test(`紹介文欄は画面幅${viewport}pxで幅${width}pxになり保存後も内容を表示する`, { tag: "@AC-F10-2" }, async ({ page }) => {
    await page.setViewportSize({ width: viewport, height: 900 });
    await page.goto("/");
    await page.getByRole("main").getByRole("button", { name: "デモ読者として始める" }).click();
    await expect(page.getByTestId("current-user")).toBeVisible();
    await page.goto("/my/works/new");
    await page.getByLabel("小説タイトル").fill("月の駅");
    await page.getByLabel("紹介文").fill("初稿");
    await page.getByRole("button", { name: "保存" }).click();

    const edit = page.getByRole("link", { name: "小説の設定を編集" });
    await edit.click();
    const introduction = page.getByLabel("紹介文");
    await expect(introduction).toHaveValue("初稿");
    expect(await introduction.boundingBox()).toMatchObject({ x: viewport === 1280 ? 564 : 16, width, height: 160 });
    const save = page.getByRole("button", { name: "変更を保存" });
    await expect(save).toBeInViewport({ ratio: 1 });
    const catchphrase = page.getByLabel("キャッチコピー");
    const top = await introduction.evaluate((field) => field.getBoundingClientRect().top);
    const catchTop = await catchphrase.evaluate((field) => field.getBoundingClientRect().top);
    expect(Math.round(top - catchTop)).toBe(viewport === 1280 ? 134 : 163);
    expect(await save.boundingBox()).toMatchObject(
      viewport === 1280 ? { width: 100, height: 33 } : { width: 95, height: 40 },
    );
    if (viewport === 1280) {
      expect([Math.round(catchTop), Math.round(top)]).toEqual([461, 595]);
    } else {
      const saveBottom = await save.evaluate((button) => button.getBoundingClientRect().bottom);
      const labelBottom = await page
        .locator('label[for="work-catchphrase"]')
        .evaluate((label) => label.getBoundingClientRect().bottom);
      expect([Math.round(labelBottom - saveBottom), Math.round(catchTop - saveBottom)]).toEqual([52, 92]);
      await expect(page.locator('label[for="work-introduction"]')).toHaveCSS("border-bottom-width", "1px");
    }
    const revised = "月に一度だけ開く駅。\n終電を待つ二人の物語。";
    await introduction.fill(revised);
    await save.click();
    await edit.click();
    await expect(introduction).toHaveValue(revised);
  });
}
