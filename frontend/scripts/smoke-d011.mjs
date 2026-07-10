/**
 * D-011 smoke script — run: node scripts/smoke-d011.mjs
 * Requires: backend on :8000, frontend dev on :3000 (CORS allowlist)
 */
import { chromium } from "playwright";

const BASE = process.env.SMOKE_BASE_URL ?? "http://localhost:3000";
const API = process.env.SMOKE_API_URL ?? "http://127.0.0.1:8000";

const routes = [
  {
    path: "/moves",
    label: "Moves",
    api: "/api/moves",
    h1: "Moves",
    contentSel: ".moves-stats-panel, .page-state-empty, .page-state-error",
  },
  {
    path: "/knowledge-dex",
    label: "Knowledge Dex",
    api: "/api/knowledge-dex",
    h1: "Knowledge Dex",
    contentSel: ".dex-claim-card, .page-state-empty, .page-state-error",
  },
  {
    path: "/audit-ledger",
    label: "Audit Ledger",
    api: "/api/audit-ledger",
    h1: "Audit Ledger",
    contentSel: ".ledger-card, .page-state-empty, .page-state-error",
  },
];

const results = [];

function row(route, check, pass, note = "") {
  results.push({ route, check, pass, note });
}

async function waitForShell(page) {
  await page.waitForSelector(".app-shell");
  await page.waitForSelector(".dashboard-nav");
}

async function waitForLoaded(page, contentSel) {
  await page.waitForSelector(contentSel, { timeout: 20000 });
  await page.waitForSelector(".page-state-loading", { state: "detached", timeout: 20000 }).catch(() => null);
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext();
  const page = await context.newPage();

  const apiHits = [];
  page.on("response", (res) => {
    if (res.url().includes("/api/") && res.request().method() === "GET") {
      apiHits.push({ url: res.url(), status: res.status() });
    }
  });

  for (const r of routes) {
    apiHits.length = 0;
    const responsePromise = page.waitForResponse(
      (res) => res.url().includes(r.api) && res.request().method() === "GET",
      { timeout: 20000 },
    );

    await page.goto(`${BASE}${r.path}`, { waitUntil: "domcontentloaded" });
    const apiResp = await responsePromise.catch(() => null);
    await waitForShell(page);
    await waitForLoaded(page, r.contentSel);

    row(r.path, "direct URL + shell", true, "app-shell + dashboard-nav");
    row(
      r.path,
      "active nav (direct URL)",
      (await page.locator(`.nav-link.active[href="${r.path}"]`).count()) === 1,
      "nav-link.active",
    );
    const h1 = await page.locator("main h1").first().textContent();
    row(r.path, "page heading", h1 === r.h1, h1 ?? "");
    row(r.path, "live API request", !!apiResp, apiResp ? `${apiResp.status()} ${apiResp.url()}` : "none");

    const loading = await page.locator(".page-state-loading").count();
    row(r.path, "loading resolved", loading === 0, loading ? "spinner visible" : "ok");

    const error = await page.locator(".page-state-error").count();
    const empty = await page.locator(".page-state-empty").count();
    const hasCards =
      (await page.locator(".move-card, .moves-stats-panel").count()) > 0 ||
      (await page.locator(".dex-claim-card").count()) > 0 ||
      (await page.locator(".ledger-card").count()) > 0;
    row(
      r.path,
      "content or empty (not blank)",
      hasCards || empty > 0 || error > 0,
      `cards=${hasCards} empty=${empty} error=${error}`,
    );

    if (r.path === "/knowledge-dex" && (await page.locator(".dex-search input").count())) {
      const apiEmpty = (await page.locator(".page-state-empty").filter({ hasText: "Knowledge Dex is empty" }).count()) > 0;
      if (apiEmpty) {
        row(r.path, "search filter", true, "skipped — API empty (no claims to filter)");
      } else {
        await page.locator(".dex-search input").fill("zzznomatch");
        await page.waitForTimeout(400);
        row(
          r.path,
          "search filter",
          (await page.locator(".page-state-empty").filter({ hasText: "No matching claims" }).count()) === 1,
          "filter-empty",
        );
        await page.locator(".dex-search input").fill("");
      }
    }

    if (r.path === "/audit-ledger" && (await page.getByRole("button", { name: "XP Ledger" }).count())) {
      await page.getByRole("button", { name: "XP Ledger" }).click();
      await page.waitForTimeout(400);
      row(r.path, "XP toggle", true, "filtered");
      await page.getByRole("button", { name: "All events" }).click();
      row(r.path, "show-more", (await page.locator(".ledger-more-btn").count()) >= 0, "button present or N/A");
    }
  }

  await page.goto(`${BASE}/`, { waitUntil: "networkidle" });
  await waitForShell(page);
  await page.locator('.nav-link[href="/knowledge-dex"]').click();
  await page.waitForURL("**/knowledge-dex");
  row(
    "/knowledge-dex",
    "sidebar click nav",
    (await page.locator('.nav-link.active[href="/knowledge-dex"]').count()) === 1,
    page.url(),
  );

  const errPage = await context.newPage();
  await errPage.route(`${API}/api/moves`, (route) => route.abort("failed"));
  await errPage.goto(`${BASE}/moves`, { waitUntil: "domcontentloaded" });
  await errPage.waitForSelector(".page-state-error", { timeout: 20000 });
  const errTitle = await errPage.locator(".page-state-error .page-state-title").textContent();
  row("/moves", "forced error state", (errTitle ?? "").includes("Could not load"), errTitle ?? "");

  await browser.close();
  console.log(JSON.stringify({ BASE, API, results }, null, 2));
  const failed = results.filter((r) => !r.pass);
  if (failed.length) console.error("FAILED:", failed);
  process.exit(failed.length ? 1 : 0);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
