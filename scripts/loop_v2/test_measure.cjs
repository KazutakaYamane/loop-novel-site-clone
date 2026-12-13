const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const { open, options, localPage } = require("./measure.cjs");

(async () => {
  const browser = await chromium.launch();
  try {
    for (const device of ["sp", "pc"]) {
      const context = await browser.newContext(options(device === "sp"));
      const page = await localPage(context);
      let both = device === "pc";
      await page.route("http://web:3000/works/2", route => route.fulfill({
        contentType: "text/html; charset=utf-8",
        body: `<main><nav aria-labelledby="contents-heading">目次</nav>
          <section aria-labelledby="details-heading" ${both ? "" : "hidden"}><dl><dt>作者</dt></dl></section>
          <button role="tab" onclick="document.querySelector('nav').hidden=true;document.querySelector('section').hidden=false">詳細</button></main>`,
      }));
      await open(page, "public-work", device);
      assert.equal(await page.locator("dl").isVisible(), both);
      await open(page, "public-work-detail", device);
      assert.equal(await page.locator("dl").isVisible(), true);
      assert.equal(await page.locator("nav").isVisible(), both);
      if (!both) {
        both = true;
        await assert.rejects(open(page, "public-work-detail", device), /初期表示/);
      }
      await context.close();
    }
  } finally {
    await browser.close();
  }
})();
