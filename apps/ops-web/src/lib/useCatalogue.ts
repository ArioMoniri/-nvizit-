"use client";
import { useEffect, useRef, useState } from "react";
import { codeOf, messageOf, readCatalogue } from "./catalogue";

export type Load<T> = { status: "loading" } | { status: "ready"; data: T } | { status: "error"; message: string; code: string };

/** A read of `/admin/v1/catalogue/<path>` that reloads when the path, its query or `nonce` changes. */
export function useCatalogue<T>(path: string | null, query: Record<string, string | undefined>, nonce: number): Load<T> {
  const [state, setState] = useState<Load<T>>({ status: "loading" });
  const key = path ? `${path}?${new URLSearchParams(Object.entries(query).filter((e): e is [string, string] => Boolean(e[1]))).toString()}` : null;
  const shown = useRef<string | null>(null);
  useEffect(() => {
    if (!path) return;
    let live = true;
    // Another question or department: nothing of the previous one stays on screen while this one loads.
    if (shown.current !== key) setState({ status: "loading" });
    shown.current = key;
    readCatalogue<T>(path, query)
      .then((data) => live && setState({ status: "ready", data }))
      .catch((e: unknown) => live && setState({ status: "error", message: messageOf(e), code: codeOf(e) }));
    return () => {
      live = false;
    };
    // `key` is the path with its query; `query` itself is a new object on every render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, nonce]);
  return state;
}
