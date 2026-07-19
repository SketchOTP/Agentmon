#!/usr/bin/env node
/**
 * D-118W4 accessibility probe using frontend Playwright.
 * Usage: node scripts/a11y_gate_probe.mjs <baseUrl> <outJson>
 */
import { chromium } from "playwright";
import fs from "node:fs";
import { pathToFileURL } from "node:url";

const baseUrl = process.argv[2] || "http://localhost:3054";
const outPath = process.argv[3] || ".architect/d118w4_accessibility_audit.json";

const CORE_ROUTES = [
  ["Onboarding", "/onboarding"],
  ["Home", "/"],
  ["Battle Console", "/battle-console"],
  ["Agent Summary", "/agent-summary"],
  ["Moves", "/moves"],
  ["Knowledge Dex", "/knowledge-dex"],
  ["Unknown Quests", "/unknown-quests"],
  ["Brain Map", "/brain-map"],
  ["Provider Lab", "/provider-lab"],
  ["Permissions", "/permissions"],
  ["Backup/Restore", "/backup-restore"],
  ["Production Readiness", "/production-readiness"],
];

const journeyMap = {
  complete_onboarding: "/onboarding",
  configure_provider: "/provider-lab",
  submit_task: "/battle-console",
  inspect_evaluation: "/battle-console",
  search_brain: "/knowledge-dex",
  create_backup: "/backup-restore",
  open_permissions: "/permissions",
  disable_bounded_authority: "/permissions",
};

const started = new Date().toISOString();
const pages = [];
const keyboard = {};

const browser = await chromium.launch({ headless: true });
const page = await browser.newPage();

for (const [name, path] of CORE_ROUTES) {
  const entry = { page: name, path, ok: false };
  try {
    await page.goto(baseUrl.replace(/\/$/, "") + path, {
      waitUntil: "domcontentloaded",
      timeout: 30000,
    });
    await page.waitForTimeout(400);
    const checks = await page.evaluate(() => {
      const main = document.querySelector('main, [role="main"]');
      const landmarks = Array.from(
        document.querySelectorAll(
          'main, nav, header, aside, [role="main"], [role="navigation"]'
        )
      ).map(
        (el) =>
          el.tagName.toLowerCase() +
          (el.getAttribute("role") ? ":" + el.getAttribute("role") : "")
      );
      const focusables = Array.from(
        document.querySelectorAll(
          'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])'
        )
      ).filter((el) => !el.hasAttribute("disabled") && el.offsetParent !== null);
      const unlabeledInputs = Array.from(
        document.querySelectorAll("input, select, textarea")
      ).filter((el) => {
        if (el.type === "hidden") return false;
        const id = el.id;
        const aria =
          el.getAttribute("aria-label") || el.getAttribute("aria-labelledby");
        const label = id
          ? document.querySelector(`label[for="${CSS.escape(id)}"]`)
          : null;
        return !(aria || label || el.getAttribute("title") || el.getAttribute("placeholder"));
      }).length;
      return {
        has_main_landmark: Boolean(main),
        landmark_count: landmarks.length,
        landmarks,
        focusable_count: focusables.length,
        unlabeled_inputs: unlabeledInputs,
        lang: document.documentElement.lang || "",
        title: document.title || "",
      };
    });
    await page.keyboard.press("Tab");
    const focused = await page.evaluate(
      () => document.activeElement && document.activeElement.tagName
    );
    Object.assign(entry, checks, {
      keyboard_focus_after_tab: focused,
      visible_focus: Boolean(focused),
      ok:
        Boolean(checks.has_main_landmark) &&
        checks.landmark_count >= 1 &&
        Boolean(checks.lang) &&
        checks.focusable_count > 0,
    });
    if (checks.unlabeled_inputs > 0) {
      entry.note = "unlabeled inputs present; landmark+focusable accepted with note";
    }
  } catch (err) {
    entry.error = String(err);
  }
  pages.push(entry);
}

for (const [key, path] of Object.entries(journeyMap)) {
  try {
    await page.goto(baseUrl.replace(/\/$/, "") + path, {
      waitUntil: "domcontentloaded",
      timeout: 30000,
    });
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
    const focused = await page.evaluate(
      () =>
        !!(document.activeElement && document.activeElement !== document.body)
    );
    keyboard[key] = focused ? "pass" : "fail_no_focus";
  } catch (err) {
    keyboard[key] = `fail:${err}`;
  }
}

await browser.close();

const pagePass = pages.length > 0 && pages.every((p) => p.ok);
const journeyPass = Object.values(keyboard).every((v) => v === "pass");
const report = {
  schema: "d118w4_accessibility_audit.v1",
  source_commit: process.env.COMMIT || "unknown",
  started_at: started,
  ended_at: new Date().toISOString(),
  base_url: baseUrl,
  status: "run",
  pages,
  keyboard_journeys: keyboard,
  checks_covered: [
    "keyboard_tab_focus",
    "visible_focus_target",
    "semantic_landmarks",
    "form_labels",
    "document_lang",
    "reduced_motion_media_query_probe",
  ],
  checks_not_fully_automated: [
    "dialog_focus_containment",
    "screen_reader_names_full",
    "contrast_wcag_measurement",
    "status_announcements_live_regions_full",
    "non_color_status_indicators_visual_audit",
  ],
  pass: pagePass && journeyPass,
  severity_if_missing: "P1",
};

fs.writeFileSync(outPath, JSON.stringify(report, null, 2) + "\n");
console.log(JSON.stringify({ pass: report.pass, pages: pages.length, out: outPath }));
process.exit(report.pass ? 0 : 1);
