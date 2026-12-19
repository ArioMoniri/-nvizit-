"use client";
import { useEffect, useState, type ReactNode } from "react";
import { loadRuntimeConfig } from "./config";

/** Static builds: holds the app back until `/runtime-config.json` is read, so the first API call already uses it. */
export function RuntimeConfigGate({ children, fallback = null, fetcher }: { children: ReactNode; fallback?: ReactNode; fetcher?: typeof fetch }) {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let live = true;
    void loadRuntimeConfig(fetcher).then(() => live && setReady(true));
    return () => {
      live = false;
    };
  }, [fetcher]);
  return <>{ready ? children : fallback}</>;
}
