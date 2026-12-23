"use client";
import { useEffect, useState } from "react";
import { MEDIA, type ShellMode } from "./breakpoints";

/** The shell mode of the current viewport (`full` before the first measurement and without `matchMedia`). */
export function useShellMode(): ShellMode {
  const [mode, setMode] = useState<ShellMode>("full");
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const drawer = window.matchMedia(MEDIA.drawer);
    const rail = window.matchMedia(MEDIA.rail);
    const read = () => setMode(drawer.matches ? "drawer" : rail.matches ? "rail" : "full");
    read();
    drawer.addEventListener("change", read);
    rail.addEventListener("change", read);
    return () => {
      drawer.removeEventListener("change", read);
      rail.removeEventListener("change", read);
    };
  }, []);
  return mode;
}
