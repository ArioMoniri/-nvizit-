"use client";
import { useEffect, useState } from "react";
import { dictFor, toLang, type Lang } from "@/i18n";

/** A missing page, in the screen's own language (the session's, on `<html lang>`), never Turkish to an en/ar/ru patient. */
export default function NotFound() {
  const [lang, setLang] = useState<Lang>("tr");
  useEffect(() => setLang(toLang(document.documentElement.lang)), []);
  return (
    <main className="pw-main">
      <p className="pw-lead">{dictFor(lang).common.notFound}</p>
    </main>
  );
}
