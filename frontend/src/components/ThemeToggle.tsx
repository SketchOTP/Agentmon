"use client";

import { useEffect, useState } from "react";

type Theme = "monster" | "operator";

const STORAGE_KEY = "agentmon-theme";

function applyTheme(theme: Theme) {
  document.documentElement.setAttribute("data-theme", theme);
}

export default function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>("monster");

  useEffect(() => {
    const stored = localStorage.getItem(STORAGE_KEY) as Theme | null;
    const initial = stored === "operator" ? "operator" : "monster";
    setTheme(initial);
    applyTheme(initial);
  }, []);

  function toggleTheme() {
    const next: Theme = theme === "monster" ? "operator" : "monster";
    setTheme(next);
    applyTheme(next);
    localStorage.setItem(STORAGE_KEY, next);
  }

  return (
    <button type="button" className="theme-toggle" onClick={toggleTheme}>
      Theme: {theme === "monster" ? "Monster UI" : "Operator UI"}
    </button>
  );
}
