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
    const bar = await save.evaluate((button) => {
      const { width, bottom } = button.parentElement!.getBoundingClientRect();
      return { width, gapBelow: Math.round(window.innerHeight - bottom) };
    });
    expect(bar).toEqual({ width: viewport === 1280 ? 1012 : 412, gapBelow: 0 });
    if (viewport === 1280) {
      expect([Math.round(catchTop), Math.round(top)]).toEqual([461, 595]);
    } else {
      const heading = page.getByRole("heading", { name: "小説情報" });
      await expect(heading).toHaveCSS("text-align", "center");
      const genreBottom = await page
        .getByText("詩・童話・その他", { exact: true })
        .evaluate((choice) => choice.getBoundingClientRect().bottom);
      const headingBox = await heading.evaluate((title) => title.getBoundingClientRect().toJSON());
      const labelBottom = await page
        .locator('label[for="work-catchphrase"]')
        .evaluate((label) => label.getBoundingClientRect().bottom);
      expect([headingBox.width, Math.round(headingBox.bottom - genreBottom)]).toEqual([412, 81]);
      expect([Math.round(labelBottom - genreBottom), Math.round(catchTop - genreBottom)]).toEqual([128, 168]);
      await expect(page.locator('label[for="work-introduction"]')).toHaveCSS("border-bottom-width", "1px");
    }
    await page.getByLabel("タグ8").scrollIntoViewIfNeeded();
    await expect(save).toBeInViewport({ ratio: 1 });
    const revised = "月に一度だけ開く駅。\n終電を待つ二人の物語。";
    await introduction.fill(revised);
    await save.click();
    await edit.click();
    await expect(introduction).toHaveValue(revised);
  });
}

test("スマホの小説設定では長いタイトルでも保存帯の下に紹介文が続く", { tag: "@AC-F10-2" }, async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 836 });
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ読者として始める" }).click();
  await expect(page.getByTestId("current-user")).toBeVisible();
  await page.goto("/my/works/new");
  await page.getByLabel("小説タイトル").fill("月の駅".repeat(30));
  await page.getByLabel("紹介文").fill("初稿");
  await page.getByRole("button", { name: "保存" }).click();
  await page.getByRole("link", { name: "小説の設定を編集" }).click();
  await expect(page.getByLabel("紹介文")).toHaveValue("初稿");
  const positions = await page.locator('main:has(> form) > h1, #genre-heading, #work-introduction').evaluateAll(
    (elements) => elements.map((element) => Math.round(element.getBoundingClientRect().top)),
  );
  expect(positions).toEqual([95, 373, 1076]);
});

test("小説設定の見出しをPCで編集の右に置き、スマホで保存帯の下にキャッチコピーの案内を表示する", { tag: "@AC-F10-2" }, async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 });
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ読者として始める" }).click();
  await expect(page.getByTestId("current-user")).toBeVisible();
  await page.goto("/my/works/new");
  await page.getByLabel("小説タイトル").fill("月の駅");
  await page.getByRole("button", { name: "保存" }).click();
  await page.getByRole("link", { name: "小説の設定を編集" }).click();
  const label = page.locator('label[for="work-catchphrase"]');
  await expect(label).toBeVisible();
  const save = page.getByRole("button", { name: "変更を保存" });
  const saveBottom = await save.evaluate((button) => button.getBoundingClientRect().bottom);
  expect.soft(saveBottom).toBeLessThanOrEqual(await label.evaluate((node) => node.getBoundingClientRect().top));
  for (const item of [label, page.getByText(/読者の関心/)]) {
    expect.soft(await item.evaluate((node) => {
      const box = node.getBoundingClientRect();
      return node.contains(document.elementFromPoint(box.left + 8, box.top + box.height / 2));
    })).toBe(true);
  }
  await page.setViewportSize({ width: 1280, height: 800 });
  const settings = page.getByText("基本設定とオプション");
  await expect(settings).toBeVisible();
  const edit = await page.getByRole("heading", { name: "編集", exact: true }).evaluate((node) => node.getBoundingClientRect().toJSON());
  const box = await settings.boundingBox();
  expect(box?.x).toBeGreaterThan(edit.right);
  expect(box?.y).toBeLessThan(edit.bottom);
});

test("小説設定のジャンルは両幅で行間を8pxに保つ", { tag: "@AC-F10-2" }, async ({ page }) => {
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ読者として始める" }).click();
  await expect(page.getByTestId("current-user")).toBeVisible();
  await page.goto("/my/works/new");
  await page.getByLabel("小説タイトル").fill("星の駅");
  await page.getByRole("button", { name: "保存" }).click();
  await page.getByRole("link", { name: "小説の設定を編集" }).click();
  const genres = page.getByRole("group", { name: "ジャンル", exact: true });
  await expect(genres).toBeVisible();
  for (const width of [1280, 412]) {
    await page.setViewportSize({ width, height: 900 });
    const rows = await genres.locator("label").evaluateAll((labels) =>
      [...new Set(labels.map((label) => Math.round(label.getBoundingClientRect().top + window.scrollY)))],
    );
    expect.soft(rows).toEqual(width === 1280 ? [290, 332] : [559, 598, 637, 676, 715]);
  }
});

test("小説設定のPCのタブとスマホの保存ボタンを参照位置に配置する", { tag: "@AC-F10-2" }, async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ読者として始める" }).click();
  await expect(page.getByTestId("current-user")).toBeVisible();
  await page.goto("/my/works/new");
  await page.getByLabel("小説タイトル").fill("月の駅".repeat(30));
  await page.getByRole("button", { name: "保存" }).click();
  await page.getByRole("link", { name: "小説の設定を編集" }).click();
  const tab = page.getByText("基本設定とオプション");
  await expect(tab).toBeVisible();
  const position = await tab.evaluate((node) => {
    const range = document.createRange();
    range.selectNodeContents(node);
    const rect = range.getBoundingClientRect();
    return [Math.round(rect.left), Math.round(rect.top + rect.height / 2)];
  });
  expect.soft(position).toEqual([1040, 63]);
  const edit = page.getByRole("heading", { name: "編集", exact: true });
  expect.soft(await edit.evaluate((node) => node.getBoundingClientRect().right)).toBeLessThan(1040);
  await page.setViewportSize({ width: 412, height: 915 });
  const save = page.getByRole("button", { name: "変更を保存" });
  expect.soft((await save.boundingBox())?.y).toBe(781);
});

for (const { name, viewport, expected } of [
  {
    name: "PC",
    viewport: { width: 1280, height: 800 },
    expected: {
      statusRight: 369,
      titleX: 399,
      titleY: 108,
      completedIcon: ["29px", "27px"],
      ratingY: 854,
      ratingHeight: 33,
      ratingGap: 36,
      tagInputY: 976,
      cancelTextY: 756,
      introductionGap: 67,
    },
  },
  {
    name: "スマホ",
    viewport: { width: 412, height: 915 },
    expected: {
      statusRight: 396,
      titleX: 16,
      titleY: 283,
      completedIcon: ["14px", "13px"],
      ratingY: 1366,
      ratingHeight: 31,
      ratingGap: 31,
      tagInputY: 1516,
      cancelTextY: 795,
      introductionGap: 59,
    },
  },
]) {
  test(`小説設定の${name}の部品を参照の位置と寸法と選択表示に揃える`, { tag: "@AC-F10-2" }, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto("/");
    await page.getByRole("main").getByRole("button", { name: "デモ読者として始める" }).click();
    await expect(page.getByTestId("current-user")).toBeVisible();
    await page.goto("/my/works/new");
    await page.getByLabel("小説タイトル").fill("月の駅");
    await page.getByRole("button", { name: "保存" }).click();
    await page.getByRole("link", { name: "小説の設定を編集" }).click();
    const form = page.getByRole("form", { name: "小説の設定" });
    await expect(form).toBeVisible();
    for (const label of ["詩・童話・その他", "残酷描写有り"]) {
      await form.getByText(label, { exact: true }).click();
      await expect.soft(form.getByText(label, { exact: true })).toHaveCSS("font-weight", "700");
    }
    const crumb = page.getByRole("navigation", { name: "パンくずリスト" }).getByRole("link", { name: "小説" });
    await expect.soft(crumb).toHaveCSS("color", "rgb(102, 102, 102)");

    const measured = await form.evaluate((node) => {
      window.scrollTo(0, 0);
      const box = (element: Element) => {
        const { x, y, right, bottom, height } = element.getBoundingClientRect();
        return { x: Math.round(x), top: y + window.scrollY, right: Math.round(right), bottom: bottom + window.scrollY, height };
      };
      const legends = [...node.querySelectorAll("legend")];
      const ratingLegend = legends.find((legend) => legend.textContent === "セルフレイティング")!;
      const tagLegend = legends.find((legend) => legend.textContent === "タグ")!;
      const completed = node.querySelector('input[value="completed"]')!.nextElementSibling!;
      const icon = getComputedStyle(completed, "::before");
      const title = box(node.querySelector("#work-title")!);
      const rating = box(ratingLegend.parentElement!.querySelector("label")!);
      const cancel = document.createRange();
      cancel.selectNodeContents([...node.querySelectorAll("a")].find((link) => link.textContent === "キャンセル")!);
      return {
        statusRight: box(completed).right,
        titleX: title.x,
        titleY: Math.round(title.top),
        completedIcon: [icon.width, icon.height],
        ratingY: Math.round(rating.top),
        ratingHeight: rating.height,
        ratingGap: Math.round(box(tagLegend).top - rating.bottom),
        tagInputY: Math.round(box(tagLegend.parentElement!.querySelector("input")!).top),
        cancelTextY: Math.round(cancel.getBoundingClientRect().top),
        introductionGap: Math.round(box(ratingLegend).top - box(node.querySelector("#work-introduction")!).bottom),
      };
    });
    for (const key of Object.keys(expected) as (keyof typeof expected)[]) {
      expect.soft(measured[key], key).toEqual(expected[key]);
    }

    if (viewport.width === 412) {
      const tabCenter = await form.getByText("基本設定とオプション").evaluate((node) => {
        const range = document.createRange();
        range.selectNodeContents(node);
        const { top, height } = range.getBoundingClientRect();
        return top + window.scrollY + height / 2;
      });
      expect.soft(Math.abs(tabCenter - 147)).toBeLessThanOrEqual(1);
      for (const label of [
        form.locator('label[for="work-title"]'),
        form.locator('label[for="work-catchphrase"]'),
        form.locator('label[for="work-introduction"]'),
        form.locator("legend", { hasText: "セルフレイティング" }),
        form.locator("legend", { hasText: /^タグ$/ }),
      ]) {
        await expect.soft(label).toHaveCSS("font-size", "11px");
      }
    }

    const running = form.getByText("連載中", { exact: true });
    const completed = form.getByText("完結済", { exact: true });
    for (const selected of [running, completed]) {
      await selected.click();
      await expect.soft(selected).toHaveCSS("font-weight", "700");
      await expect.soft(running).toHaveCSS("border-radius", "3px 0px 0px 3px");
      await expect.soft(completed).toHaveCSS("border-radius", "0px 3px 3px 0px");
    }
  });
}
