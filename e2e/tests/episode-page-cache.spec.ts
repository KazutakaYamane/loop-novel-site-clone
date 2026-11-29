import { randomUUID } from "node:crypto";
import type { Page } from "@playwright/test";
import { expect, newClient, test, uniqueClientAddress } from "../support/clientAddress";

// 話ページは Next.js のサーバーにキャッシュされる(docs/adr/0035)。
// ゲストが先に開いてキャッシュを作った後で公開・作品の設定の変更をしても、次に開いたときに新しい内容が出ることを確かめる

const notFound = "お探しのページは見つかりませんでした";

async function startAsDemoAuthor(page: Page): Promise<{ workId: string; draftId: string }> {
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ作者として始める" }).click();
  await expect(page).toHaveURL(/\/my\/works\/\d+\/episodes\/\d+\/edit$/);
  const [, workId, draftId] = new URL(page.url()).pathname.match(/\/works\/(\d+)\/episodes\/(\d+)\/edit$/) ?? [];
  return { workId, draftId };
}

test("an episode that a guest opened before it was published shows up once it is published", async ({ page, browser, baseURL }) => {
  const { workId, draftId } = await startAsDemoAuthor(page);
  const title = `キャッシュの後に公開する話 ${randomUUID().slice(0, 8)}`;

  const guest = await newClient(browser, baseURL, uniqueClientAddress());
  const guestPage = await guest.newPage();
  await guestPage.goto(`/works/${workId}/episodes/${draftId}`);
  await expect(guestPage.getByRole("heading", { name: notFound })).toBeVisible();

  await page.getByLabel("エピソードタイトル").fill(title);
  await page.getByRole("button", { name: "公開する" }).click();
  await expect(page).toHaveURL(`/my/works/${workId}`);

  await guestPage.goto(`/works/${workId}/episodes/${draftId}`);
  await expect(guestPage.getByRole("heading", { level: 1, name: title })).toBeVisible();
  await guest.close();
});

test("a new work title shows on an episode page that a guest has already opened", async ({ page, browser, baseURL }) => {
  const { workId } = await startAsDemoAuthor(page);
  await page.goto(`/works/${workId}`);
  await page.getByRole("navigation", { name: "目次" }).getByRole("link").first().click();
  await expect(page).toHaveURL(new RegExp(`/works/${workId}/episodes/\\d+$`));
  const episodePath = new URL(page.url()).pathname;

  const guest = await newClient(browser, baseURL, uniqueClientAddress());
  const guestPage = await guest.newPage();
  await guestPage.goto(episodePath);
  await expect(guestPage.getByRole("heading", { level: 1 })).toBeVisible();

  const title = `変えた作品のタイトル ${randomUUID().slice(0, 8)}`;
  await page.goto(`/my/works/${workId}/edit`);
  await page.getByLabel("小説タイトル").fill(title);
  await page.getByRole("button", { name: "変更を保存" }).click();
  await expect(page).toHaveURL(`/my/works/${workId}`);

  await guestPage.goto(episodePath);
  await expect(guestPage.getByRole("main").getByRole("link", { name: title, exact: true })).toBeVisible();
  await expect(guestPage).toHaveTitle(new RegExp(title));
  await guest.close();
});
