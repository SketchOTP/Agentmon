"use client";

import { useEffect, useRef } from "react";

import { drawBattleScene, type BattleSceneState } from "@/lib/battleScene";

const CANVAS_W = 320;
const CANVAS_H = 180;

type Props = {
  state: BattleSceneState;
};

export default function BattleScene({ state }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    drawBattleScene(ctx, state, CANVAS_W, CANVAS_H);
  }, [state]);

  return (
    <canvas
      ref={canvasRef}
      className="battle-scene-canvas"
      data-testid="battle-scene-canvas"
      width={CANVAS_W}
      height={CANVAS_H}
      aria-label="Battle scene"
    />
  );
}
