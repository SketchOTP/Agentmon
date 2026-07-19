import assert from "node:assert/strict";
import fs from "node:fs";

const hubRoutesPath = new URL("../src/lib/hubRoutes.ts", import.meta.url);
const routesPath = new URL("../src/lib/routes.ts", import.meta.url);
const hubSrc = fs.readFileSync(hubRoutesPath, "utf8");
const routesSrc = fs.readFileSync(routesPath, "utf8");

for (const href of ["/battle-console", "/moves", "/provider-lab", "/backup-restore"]) {
  assert.match(hubSrc, new RegExp(href.replace("/", "\\/")));
}

assert.match(hubSrc, /export const HUB_PRIMARY_DOORS/);
assert.match(hubSrc, /export function hubMenuRoutes\(\)/);
assert.match(hubSrc, /DASHBOARD_ROUTES\.filter\(\(route\) => route\.href !== "\/"\)/);

const dashboardHrefs = [...routesSrc.matchAll(/\{\s*href:\s*"([^"]+)"/g)].map((match) => match[1]);
assert.ok(dashboardHrefs.includes("/"));
const expectedMenu = dashboardHrefs.filter((href) => href !== "/");

const doorHrefs = [...hubSrc.matchAll(/href:\s*"([^"]+)"/g)].map((match) => match[1]);
assert.ok(doorHrefs.length >= 8, "expected at least 8 primary hub doors");

const menuSet = new Set(expectedMenu);
for (const href of doorHrefs) {
  assert.ok(menuSet.has(href), `primary door missing from dashboard routes: ${href}`);
}

console.log("hub routes check ok");
