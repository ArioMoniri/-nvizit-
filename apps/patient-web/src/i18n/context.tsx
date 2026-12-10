"use client";
import { createContext, useContext, useLayoutEffect, useMemo, type ReactNode } from "react";
import { dictFor, dirOf, type Dict, type Dir, type Lang } from "./index";

export interface I18n {
  lang: Lang;
  dir: Dir;
  t: Dict;
}

const I18nContext = createContext<I18n>({ lang: "tr", dir: "ltr", t: dictFor("tr") });

/**
 * Language of the screen being shown. Sets `<html lang dir>` to match, so one provider must be
 * mounted per screen tree (staff screens: "tr"; the patient session: the session language).
 */
export function I18nProvider({ lang, children }: { lang: Lang; children: ReactNode }) {
  const value = useMemo<I18n>(() => ({ lang, dir: dirOf(lang), t: dictFor(lang) }), [lang]);
  useLayoutEffect(() => {
    const html = document.documentElement;
    html.lang = value.lang;
    html.dir = value.dir;
  }, [value]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18n {
  return useContext(I18nContext);
}
