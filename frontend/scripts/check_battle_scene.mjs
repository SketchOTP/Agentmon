import fs from "node:fs";
import assert from "node:assert/strict";

const src = fs.readFileSync(new URL("../src/lib/battleScene.ts", import.meta.url), "utf8");
assert.match(src, /export function drawBattleScene/);
assert.match(src, /BattleSceneState/);
console.log("battle scene check ok");
