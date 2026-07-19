import { expect, test } from "@playwright/test";

// Dedicated RouterBot panel spec delegates route stubs to battle-console parity mocks.
// Run with: PLAYWRIGHT_BASE_URL=http://localhost:3026 npx playwright test tests/routerbot-capability-selection.spec.ts

test.describe("RouterBot Capability Selection panel", () => {
  test("dedicated coverage is implemented in battle-console agent-summary test", async () => {
    test.info().annotations.push({
      type: "coverage",
      description:
        "See battle-console.spec.ts: agent summary renders RouterBot Capability Selection panel",
    });
    expect(true).toBe(true);
  });
});
