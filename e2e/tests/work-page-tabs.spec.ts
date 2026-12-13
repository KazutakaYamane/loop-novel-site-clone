import type { Page } from "@playwright/test";
import { expect, test } from "../support/clientAddress";

const phone = { width: 412, height: 915 };
const desktop = { width: 1280, height: 800 };

async function openWork(page: Page) {
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "デモ作者として始める" }).click();
  await expect(page).toHaveURL(/\/my\/works\/\d+\/episodes\/\d+\/edit$/);
  const path = new URL(page.url()).pathname.split("/episodes/")[0].replace(/^\/my/, "");
  await page.goto(`/my${path}/edit`);
  await page.getByLabel("キャッチコピー").fill("潮の向こうから届く便り");
  await page.getByLabel("紹介文").fill("岬にある灯台の手帖をめぐる話。");
  await page.getByRole("button", { name: "変更を保存" }).click();
  await expect(page).toHaveURL(`/my${path}`);
  await page.goto(path);
  return path;
}

test("switch between contents and details and read an episode", {
  tag: ["@AC-F9167-1", "@AC-F9167-2", "@AC-F9167-3"],
}, async ({ page }) => {
  await page.setViewportSize(phone);
  const path = await openWork(page);
  const main = page.getByRole("main");
  const contents = main.getByRole("navigation", { name: "目次" });
  const table = main.locator("dl");
  const index = main.getByRole("button", { name: "目次" });
  const details = main.getByRole("button", { name: "詳細" });
  const summary = async () => {
    await expect(main.getByRole("heading", { name: "灯台守の手帖" })).toBeVisible();
    await expect(main.getByTestId("work-author")).toContainText("デモ作者");
    await expect(main.getByText("潮の向こうから届く便り")).toBeVisible();
    await expect(main.getByText("岬にある灯台の手帖をめぐる話。")).toBeVisible();
  };
  await summary();
  await expect(index).toHaveAttribute("aria-pressed", "true");
  await expect(index).toHaveCSS("height", "45px");
  await expect(details).toHaveAttribute("aria-pressed", "false");
  await expect(contents).toHaveCSS("width", "412px");
  await expect(contents.getByRole("link")).toHaveText(["第1話 岬の灯台"]);
  await expect(table).toBeHidden();

  await details.click();
  await expect(page).toHaveURL(path);
  await summary();
  await expect(details).toHaveAttribute("aria-pressed", "true");
  await expect(index).toHaveAttribute("aria-pressed", "false");
  await expect(contents).toBeHidden();
  await expect(table).toBeVisible();
  await expect(table).toHaveCSS("width", "380px");
  await expect(table.locator("dt").first()).toHaveCSS("width", "158px");
  await expect(table.locator("dd").first()).toHaveCSS("width", "218px");
  await expect(table.locator("div").first()).toHaveCSS("column-gap", "4px");

  await index.click();
  await expect(page).toHaveURL(path);
  await expect(index).toHaveAttribute("aria-pressed", "true");
  await expect(table).toBeHidden();
  await contents.getByRole("link", { name: "第1話 岬の灯台" }).click();
  await expect(page).toHaveURL(/\/episodes\/\d+$/);
  await expect(main.getByRole("heading", { name: "第1話 岬の灯台" })).toBeVisible();
});

test("desktop shows both sections and returning from an episode restores contents", {
  tag: "@AC-F9167-4",
}, async ({ page }) => {
  await page.setViewportSize(desktop);
  const path = await openWork(page);
  const main = page.getByRole("main");
  const details = main.getByRole("button", { name: "詳細" });
  const contents = main.getByRole("navigation", { name: "目次" });
  const checkDesktop = async () => {
    await expect(details).toBeHidden();
    await expect(main.getByRole("button", { name: "目次" })).toBeHidden();
    await expect(contents).toBeVisible();
    await expect(contents).toHaveCSS("width", "420px");
    await expect(main.locator("dl")).toBeVisible();
    await expect(main.locator("dl")).toHaveCSS("width", "325px");
  };
  await checkDesktop();
  await page.setViewportSize(phone);
  await details.click();
  await expect(contents).toBeHidden();
  await page.setViewportSize(desktop);
  await checkDesktop();
  await contents.getByRole("link").click();
  await expect(page).toHaveURL(/\/episodes\/\d+$/);
  await page.setViewportSize(phone);
  await main.getByRole("link", { name: "目次" }).click();
  await expect(page).toHaveURL(path);
  await expect(contents).toBeVisible();
  await expect(main.locator("dl")).toBeHidden();
});
