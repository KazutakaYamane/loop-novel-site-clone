import { expect, test } from "../support/clientAddress";

test("mobile contents background and detail row separators", {
  tag: ["@AC-F9167-1", "@AC-F9167-2"],
}, async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 });
  await page.goto("/");
  const main = page.getByRole("main");
  await main.getByRole("button", { name: "デモ作者として始める" }).click();
  await expect(page).toHaveURL(/\/my\/works\/\d+\/episodes\/\d+\/edit$/);
  await page.goto(new URL(page.url()).pathname.split("/episodes/")[0].replace(/^\/my/, ""));
  const list = main.getByRole("navigation", { name: "目次" }).locator("ol");
  await expect(list).toHaveCSS("background-color", "rgb(242, 241, 240)");

  await main.getByRole("button", { name: "詳細" }).click();
  const table = main.locator("dl");
  await expect(table).toBeVisible();
  const switcherBottom = await main.locator("[data-details]").evaluate((el) => el.getBoundingClientRect().bottom);
  const tableTop = await table.evaluate((el) => el.getBoundingClientRect().top);
  expect(tableTop - switcherBottom).toBe(8);
  await expect(table).toHaveCSS("row-gap", "8px");
  const row = table.locator("div").first();
  await expect(row).toHaveCSS("padding-block", "0px");
  await expect(row).toHaveCSS("border-bottom-width", "0px");
  const line = await table.getByText("執筆状況", { exact: true }).evaluate((label) => {
    const style = getComputedStyle(label, "::after");
    return [style.height, style.backgroundColor, style.width];
  });
  expect(line).toEqual(["1px", "rgb(221, 221, 221)", "98px"]);
});
