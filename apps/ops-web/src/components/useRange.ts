"use client";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback } from "react";
import { RANGE_PARAM, rangeFromParam, rangeToParam } from "@/lib/range";
import type { RangeName } from "@/lib/types";

export function useRange(): [RangeName, (r: RangeName) => void] {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const range = rangeFromParam(params.get(RANGE_PARAM));
  const setRange = useCallback(
    (r: RangeName) => {
      const next = new URLSearchParams(params.toString());
      next.set(RANGE_PARAM, rangeToParam(r));
      router.replace(`${pathname}?${next.toString()}`, { scroll: false });
    },
    [params, pathname, router],
  );
  return [range, setRange];
}
