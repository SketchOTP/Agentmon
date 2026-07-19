export type BattleSceneState = {
  agentName: string;
  foeLabel: string;
  foeHp: number;
  foeHpMax: number;
  agentHp: number;
  agentHpMax: number;
  dialogLines: string[];
};

export function hpRatio(value: number, max: number): number {
  if (max <= 0) return 0;
  return Math.max(0, Math.min(1, value / max));
}

export function drawBattleScene(
  ctx: CanvasRenderingContext2D,
  state: BattleSceneState,
  width = 320,
  height = 180,
): void {
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = "#88c070";
  ctx.fillRect(0, 0, width, height);
  // foe platform
  ctx.fillStyle = "#3e8948";
  ctx.fillRect(180, 36, 100, 12);
  ctx.fillStyle = "#1a1c2c";
  ctx.fillRect(200, 16, 48, 32);
  // agent platform
  ctx.fillStyle = "#3e8948";
  ctx.fillRect(40, 110, 100, 12);
  ctx.fillStyle = "#b13e53";
  ctx.fillRect(56, 78, 48, 32);
  // HP bars
  const foeW = Math.floor(80 * hpRatio(state.foeHp, state.foeHpMax));
  ctx.fillStyle = "#1a1c2c";
  ctx.fillRect(170, 8, 84, 8);
  ctx.fillStyle = "#e83b3b";
  ctx.fillRect(172, 10, foeW, 4);

  const agentW = Math.floor(80 * hpRatio(state.agentHp, state.agentHpMax));
  ctx.fillStyle = "#1a1c2c";
  ctx.fillRect(8, 152, 84, 8);
  ctx.fillStyle = "#38b764";
  ctx.fillRect(10, 154, agentW, 4);

  ctx.fillStyle = "#1a1c2c";
  ctx.font = "6px monospace";
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  ctx.fillText(state.agentName.slice(0, 12), 8, 164);
  ctx.textAlign = "right";
  ctx.fillText(state.foeLabel.slice(0, 14), width - 8, 164);
}
