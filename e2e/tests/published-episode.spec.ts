import type { Page } from "@playwright/test";
import { expect, newClient, test, uniqueClientAddress } from "../support/clientAddress";

async function openPublished(page: Page) {
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ作者として始める" }).click();
  await expect(page).toHaveURL(/\/my\/works\/\d+\/episodes\/\d+\/edit$/);
  const editor = new URL(page.url()).pathname;
  const episode = editor.slice(3, -5);
  const work = episode.split("/episodes/")[0];
  await page.getByLabel("本文").fill("公開した本文");
  await page.getByRole("button", { name: "公開する" }).click();
  await expect(page).toHaveURL("/my" + work);
  await page.goto(editor);
  return { editor, episode, work };
}

const missing = "お探しのページは見つかりませんでした";
const first = "第1話 岬の灯台";
const second = "第2話 最初の便り";

test("published edits refresh cached pages and withdrawal removes links", {
  tag: ["@AC-F9174-1", "@AC-F9174-2", "@AC-F9174-3", "@AC-F9174-4"],
}, async ({ page, browser, baseURL }) => {
  const { editor, episode, work } = await openPublished(page);
  const title = page.getByLabel("エピソードタイトル");
  const body = page.getByLabel("本文");
  const update = page.getByRole("button", { name: "更新する" });
  const withdraw = page.getByRole("button", { name: "下書きに戻す" });
  await expect(title).toHaveValue(second);
  await expect(body).toHaveValue("公開した本文");
  await expect(update).toBeEnabled();
  await expect(withdraw).toBeEnabled();
  await expect(page.getByRole("button", { name: /下書き保存|公開する/ })).toHaveCount(0);

  const context = await newClient(browser, baseURL, uniqueClientAddress());
  const guest = await context.newPage();
  const card = guest.getByTestId("new-arrival-work").filter({ has: guest.locator(`a[href="${work}"]`) });
  const toc = guest.getByRole("navigation", { name: "目次" }).getByRole("link");
  const next = guest.getByRole("link", { name: "次の話" });
  await guest.goto("/");
  await expect(card).toContainText(second);
  await guest.goto(work);
  await expect(toc).toHaveText([first, second]);
  await toc.first().click();
  await expect(next).toHaveAttribute("href", episode);
  const previous = guest.url();
  await guest.goto(episode);
  await expect(guest.getByText("公開した本文")).toBeVisible();

  await title.fill("改題");
  await body.fill("　 \n");
  await update.click();
  await expect(body).toHaveAccessibleDescription("本文が空のエピソードは公開できません。");
  await guest.reload();
  await expect(guest.getByText("公開した本文")).toBeVisible();
  await body.fill("改稿した本文");
  await update.click();
  await expect(page.getByRole("status")).toHaveText("エピソードを更新しました。");
  await expect(page).toHaveURL(editor);
  await guest.reload();
  await expect(guest.getByRole("heading", { name: "改題" })).toBeVisible();
  await expect(guest.getByText("改稿した本文")).toBeVisible();
  await guest.goto(work);
  await expect(toc).toHaveText([first, "改題"]);
  await guest.goto("/");
  await expect(card).toContainText("改題");

  await title.fill("未保存");
  await body.fill("未保存の本文");
  await withdraw.click();
  await expect(page.getByRole("status")).toHaveText("下書きに戻しました。");
  await expect(page).toHaveURL(editor);
  await expect(title).toHaveValue("未保存");
  await expect(body).toHaveValue("未保存の本文");
  await expect(page.getByRole("button", { name: "下書き保存" })).toBeEnabled();
  await expect(page.getByRole("button", { name: "公開する" })).toBeEnabled();
  await guest.goto(episode);
  await expect(guest.getByRole("heading", { name: missing })).toBeVisible();
  await guest.goto(work);
  await expect(toc).toHaveText([first]);
  await guest.goto(previous);
  await expect(guest.getByRole("heading", { name: first })).toBeVisible();
  await expect(next).toHaveCount(0);
  await guest.goto("/");
  await expect(card).toContainText(first);
  await page.reload();
  await expect(title).toHaveValue("改題");
  await expect(body).toHaveValue("改稿した本文");
  await context.close();
});

test("withdrawing the last episode hides the work until republication", { tag: "@AC-F9174-5" }, async ({ page, browser, baseURL }) => {
  const { editor, work, episode } = await openPublished(page);
  await page.goto("/my" + work);
  await page.getByRole("link", { name: first }).click();
  const withdraw = page.getByRole("button", { name: "下書きに戻す" });
  await withdraw.click();
  await expect(page.getByRole("status")).toHaveText("下書きに戻しました。");
  await page.goto(editor);
  const context = await newClient(browser, baseURL, uniqueClientAddress());
  const guest = await context.newPage();
  const card = guest.getByTestId("new-arrival-work").filter({ has: guest.locator(`a[href="${work}"]`) });
  await guest.goto(work);
  await expect(guest.getByRole("navigation", { name: "目次" }).getByRole("link")).toHaveText([second]);
  await withdraw.click();
  await expect(page.getByRole("status")).toHaveText("下書きに戻しました。");
  await guest.reload();
  await expect(guest.getByRole("heading", { name: missing })).toBeVisible();
  await guest.goto("/");
  await expect(guest.getByTestId("new-arrivals")).toBeVisible();
  await expect(card).toHaveCount(0);
  await page.getByRole("button", { name: "公開する" }).click();
  await expect(page).toHaveURL("/my" + work);
  await guest.reload();
  await expect(card).toContainText(second);
  await guest.goto(work);
  await guest.getByRole("navigation", { name: "目次" }).getByRole("link", { name: second }).click();
  await expect(guest).toHaveURL(episode);
  await expect(guest.getByText("公開した本文")).toBeVisible();
  await context.close();
});

test("stale published editors cannot change a withdrawn draft", { tag: "@AC-F9174-6" }, async ({ page }) => {
  const { editor } = await openPublished(page);
  const stale = await page.context().newPage();
  await stale.goto(editor);
  await stale.getByLabel("本文").fill("古い画面からの更新");
  await page.getByRole("button", { name: "下書きに戻す" }).click();
  await expect(page.getByRole("status")).toHaveText("下書きに戻しました。");
  await stale.getByRole("button", { name: "更新する" }).click();
  await expect(stale.getByText("このエピソードは下書きです。画面を読み込み直してください。")).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("本文")).toHaveValue("公開した本文");
  await expect(page.getByRole("button", { name: "下書き保存" })).toBeEnabled();
});
