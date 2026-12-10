"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { errorText } from "@/booth/errors";
import { useI18n } from "@/i18n/context";

/** Loads data once (and on `reload`), with loading and patient-safe error states. */
export function useLoad<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const { t } = useI18n();
  const tRef = useRef(t);
  useEffect(() => {
    tRef.current = t;
  });

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await load());
    } catch (e) {
      setError(errorText(e, tRef.current));
    } finally {
      setLoading(false);
    }
  }, [load]);

  useEffect(() => {
    let live = true;
    load()
      .then((d) => live && setData(d))
      .catch((e: unknown) => live && setError(errorText(e, tRef.current)))
      .finally(() => live && setLoading(false));
    return () => {
      live = false;
    };
  }, [load]);

  return { data, setData, error, loading, reload };
}
