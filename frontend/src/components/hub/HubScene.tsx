"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import { apiBaseUrl } from "@/lib/api";
import { HUB_PRIMARY_DOORS, type HubDoor } from "@/lib/hubRoutes";

const CANVAS_W = 320;
const CANVAS_H = 180;
const TILE = 16;
const DOOR_W = 40;
const DOOR_H = 32;
const AVATAR_SIZE = 12;
const AVATAR_X = 154;
const AVATAR_Y = 132;

type Props = {
  avatarUrl?: string | null;
};

function doorAtPoint(doors: HubDoor[], x: number, y: number): number {
  return doors.findIndex(
    (door) => x >= door.x && x < door.x + DOOR_W && y >= door.y && y < door.y + DOOR_H,
  );
}

export default function HubScene({ avatarUrl }: Props) {
  const router = useRouter();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const avatarImgRef = useRef<HTMLImageElement | null>(null);
  const [selectedIndex, setSelectedIndex] = useState(0);

  const navigateDoor = useCallback(
    (index: number) => {
      const door = HUB_PRIMARY_DOORS[index];
      if (door) router.push(door.href);
    },
    [router],
  );

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.imageSmoothingEnabled = false;

    for (let ty = 0; ty < CANVAS_H; ty += TILE) {
      for (let tx = 0; tx < CANVAS_W; tx += TILE) {
        const checker = ((tx / TILE + ty / TILE) % 2 === 0);
        ctx.fillStyle = checker ? "#3d5a45" : "#2f4636";
        ctx.fillRect(tx, ty, TILE, TILE);
      }
    }

    HUB_PRIMARY_DOORS.forEach((door, index) => {
      const selected = index === selectedIndex;
      ctx.fillStyle = selected ? "#6b8cff" : "#4a3728";
      ctx.fillRect(door.x, door.y, DOOR_W, DOOR_H);
      ctx.strokeStyle = selected ? "#f8e45c" : "#1a120c";
      ctx.lineWidth = selected ? 2 : 1;
      ctx.strokeRect(door.x + 0.5, door.y + 0.5, DOOR_W - 1, DOOR_H - 1);

      ctx.fillStyle = "#f5f0d8";
      ctx.font = "6px monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      const label = door.label.length > 10 ? `${door.label.slice(0, 9)}…` : door.label;
      ctx.fillText(label, door.x + DOOR_W / 2, door.y + DOOR_H + 2);
    });

    const avatarImg = avatarImgRef.current;
    if (avatarImg?.complete && avatarImg.naturalWidth > 0) {
      ctx.drawImage(avatarImg, AVATAR_X, AVATAR_Y, AVATAR_SIZE, AVATAR_SIZE);
    } else {
      ctx.fillStyle = "#e85d75";
      ctx.fillRect(AVATAR_X, AVATAR_Y, AVATAR_SIZE, AVATAR_SIZE);
      ctx.fillStyle = "#1a120c";
      ctx.fillRect(AVATAR_X + 3, AVATAR_Y + 3, 2, 2);
      ctx.fillRect(AVATAR_X + 7, AVATAR_Y + 3, 2, 2);
    }
  }, [selectedIndex]);

  useEffect(() => {
    draw();
  }, [draw]);

  useEffect(() => {
    if (!avatarUrl) {
      avatarImgRef.current = null;
      draw();
      return;
    }
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      avatarImgRef.current = img;
      draw();
    };
    img.onerror = () => {
      avatarImgRef.current = null;
      draw();
    };
    img.src = avatarUrl.startsWith("http") ? avatarUrl : `${apiBaseUrl()}${avatarUrl}`;
  }, [avatarUrl, draw]);

  const handleCanvasClick = (event: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const scaleX = CANVAS_W / rect.width;
    const scaleY = CANVAS_H / rect.height;
    const x = (event.clientX - rect.left) * scaleX;
    const y = (event.clientY - rect.top) * scaleY;
    const hit = doorAtPoint(HUB_PRIMARY_DOORS, x, y);
    if (hit >= 0) {
      setSelectedIndex(hit);
      navigateDoor(hit);
    }
  };

  const handleCanvasKeyDown = (event: React.KeyboardEvent<HTMLCanvasElement>) => {
    const count = HUB_PRIMARY_DOORS.length;
    if (count === 0) return;

    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      setSelectedIndex((prev) => (prev + 1) % count);
      return;
    }
    if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      setSelectedIndex((prev) => (prev - 1 + count) % count);
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      navigateDoor(selectedIndex);
    }
  };

  return (
    <div className="hub-scene">
      <canvas
        ref={canvasRef}
        className="hub-canvas"
        data-testid="hub-canvas"
        width={CANVAS_W}
        height={CANVAS_H}
        tabIndex={0}
        role="application"
        aria-label="AgentMon world hub map"
        onClick={handleCanvasClick}
        onKeyDown={handleCanvasKeyDown}
      />
      <p className="muted hub-scene-hint">Click doors or use arrow keys + Enter on the map.</p>
    </div>
  );
}
