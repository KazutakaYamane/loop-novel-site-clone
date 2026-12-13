// Compose の e2e サービスでのみ実行する。リクエスト先をローカル UI に限定する。
const { chromium, devices } = require("playwright");
const { randomBytes } = require("node:crypto");
const origin = "http://web:3000";

async function open(page, screen, device) {
  const main = page.getByRole("main");
  const routes = {
    "layout-header": "/", "layout-footer": "/", login: "/login",
    "new-arrivals": "/", "new-arrivals-pager": "/new-arrivals?page=2",
    "public-work": "/works/2", "public-work-detail": "/works/2",
    "reading-preview": "/works/2", "missing-page": "/works/0",
  };
  await page.goto(routes[screen] || "/", { waitUntil: "domcontentloaded" });
  if (device === "sp" && ["public-work", "public-work-detail"].includes(screen)) {
    const contents = main.locator("nav[aria-labelledby=contents-heading]");
    const details = main.locator("section[aria-labelledby=details-heading] dl");
    await contents.waitFor({ state: "visible" });
    if (await details.isVisible()) throw Error("スマホの初期表示は目次のみを想定。詳細も表示されています");
    if (screen === "public-work-detail") {
      const url = page.url();
      const name = { name: "詳細", exact: true };
      await main.getByRole("tab", name).or(main.getByRole("button", name)).click();
      await details.waitFor({ state: "visible" });
      await contents.waitFor({ state: "hidden" });
      if (page.url().split("#")[0] !== url.split("#")[0]) throw Error("詳細が別ページに遷移しました");
    }
  } else if (screen === "reading-preview") {
    await main.getByRole("navigation", { name: "目次" }).getByRole("link").first().click();
    await page.getByTestId("episode-body").waitFor();
  } else if (screen === "session-notice") {
    await main.getByRole("button", { name: "デモ読者として始める" }).click();
    await page.getByTestId("current-user").waitFor();
    const other = await page.context().browser().newContext(options(false));
    try {
      await other.addCookies(await page.context().cookies());
      const tab = await localPage(other);
      await tab.goto("/");
      await tab.getByRole("banner").getByRole("button", { name: "ログアウト" }).click();
      await tab.getByRole("banner").getByRole("link", { name: "ログイン" }).waitFor();
    } finally {
      await other.close();
    }
    await page.goto("/login");
  } else if (!routes[screen]) {
    await main.getByRole("button", { name: "デモ作者として始める" }).click();
    await page.waitForURL(/\/my\/works\/\d+\/episodes\/\d+\/edit$/);
    const work = new URL(page.url()).pathname.split("/episodes/")[0];
    if (screen === "workspace-works") await page.goto("/my");
    else if (screen === "workspace-episodes") await page.goto(work);
    else if (screen === "work-settings") await page.goto(work + "/edit");
    else if (screen !== "episode-editor") throw Error("未登録画面");
  }
}

function options(mobile) {
  const address = randomBytes(12).toString("hex").match(/.{4}/g).join(":");
  return {
    ...devices[mobile ? "Pixel 7" : "Desktop Chrome"],
    viewport: mobile ? { width: 412, height: 915 } : { width: 1280, height: 800 },
    baseURL: origin, serviceWorkers: "block", locale: "ja-JP", timezoneId: "Asia/Tokyo",
    extraHTTPHeaders: { "X-Forwarded-For": "2001:db8:" + address },
  };
}

async function localPage(context) {
  await context.route("**/*", route =>
    new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  await context.routeWebSocket("**/*", socket => {
    if (new URL(socket.url()).origin === "ws://web:3000") socket.connectToServer();
    else socket.close();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  return page;
}

async function capture(browser, screen, device, selectors) {
  const context = await browser.newContext(options(device === "sp"));
  try {
    const page = await localPage(context);
    await open(page, screen, device);
    const values = {};
    for (const selector of selectors) {
      const el = selector.startsWith("label=")
        ? page.getByLabel(selector.slice(6), { exact: true })
        : page.locator(selector).first();
      await el.waitFor({ state: "visible" });
      values[selector] = await el.evaluate(async node => {
        await document.fonts.ready;
        const css = getComputedStyle(node);
        const rect = node.getBoundingClientRect();
        const color = value => value.replace(/^rgb\((\d+), (\d+), (\d+)\)$/,
          (_, r, g, b) => "#" + [r, g, b].map(x => Number(x).toString(16).padStart(2, "0")).join(""));
        const left = parseFloat(css.paddingLeft) + parseFloat(css.borderLeftWidth);
        const right = parseFloat(css.paddingRight) + parseFloat(css.borderRightWidth);
        return { width: rect.width, height: rect.height, x: rect.x, y: rect.y,
          contentWidth: rect.width - left - right, contentX: rect.x + left,
          font: parseFloat(css.fontSize), line: parseFloat(css.lineHeight),
          weight: Number(css.fontWeight), position: css.position,
          color: color(css.color), background: color(css.backgroundColor),
          visible: rect.width > 0 && rect.height > 0 && node.checkVisibility({opacityProperty:true,visibilityProperty:true}) };
      });
    }
    const image = await page.screenshot({ animations: "disabled", caret: "hide", scale: "css",
      fullPage: true, mask: [page.getByTestId("current-user")] });
    return {values, png: image.toString("base64")};
  } finally {
    await context.close();
  }
}

module.exports = { open, options, localPage };
if (!module.parent) (async () => {
  const browser = await chromium.launch();
  try {
    for (const [screen, selectors] of Object.entries(JSON.parse(process.argv[2]))) {
      for (const device of ["pc", "sp"]) {
        try {
          console.log(JSON.stringify({screen, device, ...await capture(browser, screen, device, selectors)}));
        } catch (error) {
          console.log(JSON.stringify({screen, device, error: error.message.split("\n").slice(0,3).join(" ").slice(0,300)}));
        }
      }
    }
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error.message); process.exitCode = 1; });
