"use client";
import { useSyncExternalStore } from "react";
import { dictFor, toLang } from "@/i18n";

const noSubscribe = () => () => {};
const pageLang = () => document.documentElement.lang;
const serverLang = () => "tr";

/** A missing page, in the screen's own language (the session's, on `<html lang>`), never Turkish to an en/ar/ru patient. */
export default function NotFound() {
  const lang = toLang(useSyncExternalStore(noSubscribe, pageLang, serverLang));
  return (
    <main className="pw-main">
      <p className="pw-lead">{dictFor(lang).common.notFound}</p>
    </main>
  );
}
