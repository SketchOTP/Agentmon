"use client";

import { useEffect, useState } from "react";

type Theme = "pixel" | "pixel-lab";

const STORAGE_KEY = "agentmon-theme";

function applyTheme(theme: Theme) {
  document.documentElement.setAttribute("data-theme", theme);
}

export default function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>("pixel");

  useEffect(() => {
    const stored = localStorage.getItem(STORAGE_KEY);
    const initial: Theme = stored === "pixel-lab" ? "pixel-lab" : "pixel";
    setTheme(initial);
    applyTheme(initial);
  }, []);

  function toggleTheme() {
    const next: Theme = theme === "pixel" ? "pixel-lab" : "pixel";
    setTheme(next);
    applyTheme(next);
    localStorage.setItem(STORAGE_KEY, next);
  }

  return (
    <button type="button" className="theme-toggle" onClick={toggleTheme}>
      Theme: {theme === "pixel" ? "Field" : "Lab"}
    </button>
  );
}
