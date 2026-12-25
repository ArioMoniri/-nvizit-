"use client";
// GATE ONLY (C-UI, Glisse Phase 0): a test page for the throwaway gate workflow on claude/v101-glisse-gate.
// Never merged. ?m=plain is today's frosted glass, ?m=glisse the Glisse material, ?m=flat Glisse without the bend.
import "glisse/styles.css";
import "./glisse-gate.css";
import { useEffect, useState } from "react";
import { Button, Glass, SegmentedControl, Sheet, Switch } from "glisse";

const KEYS = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "⌫", "0", "↵"];

export default function GlisseGate() {
  const [mode, setMode] = useState<string | null>(null);
  const [n, setN] = useState("");
  const [on, setOn] = useState(true);
  const [yn, setYn] = useState<string | null>("evet");
  const [sheet, setSheet] = useState(false);
  useEffect(() => {
    const m = new URLSearchParams(window.location.search).get("m") ?? "glisse";
    if (m === "flat") document.documentElement.setAttribute("data-glisse-refraction", "off");
    setMode(m);
  }, []);
  if (!mode) return null;
  const press = (k: string) => setN((v) => (k === "⌫" ? v.slice(0, -1) : k === "↵" ? "" : (v + k).slice(0, 11)));
  const plain = mode === "plain";
  return (
    <main className="gg" data-mode={mode}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className="gg-bg" src="/stage/colleague.jpg" alt="" data-glisse-backdrop />
      <div className="gg-blob" aria-hidden="true" />
      {plain ? (
        <div className="gg-island gg-plain">Önvizit · {n || "—"}</div>
      ) : (
        <Glass className="gg-island">Önvizit · {n || "—"}</Glass>
      )}
      <section className="gg-row">
        {plain ? (
          <div className="gg-plain gg-seg" role="radiogroup">
            {["evet", "hayır"].map((v) => (
              <button key={v} role="radio" aria-checked={yn === v} onClick={() => setYn(v)}>{v === "evet" ? "Evet" : "Hayır"}</button>
            ))}
          </div>
        ) : (
          <SegmentedControl size="lg" className="gg-segc" items={[{ value: "evet", label: "Evet" }, { value: "hayır", label: "Hayır" }]} value={yn} onValueChange={setYn} aria-label="Evet ya da hayır" />
        )}
        {plain ? (
          <button className="gg-plain gg-sw" role="switch" aria-checked={on} aria-label="Ses" onClick={() => setOn(!on)}>{on ? "Açık" : "Kapalı"}</button>
        ) : (
          <Switch checked={on} onCheckedChange={setOn} aria-label="Ses" />
        )}
        {!plain && <Button size="lg" className="gg-tools" onClick={() => setSheet(true)}>Araçlar</Button>}
      </section>
      <div className={plain ? "gg-dock gg-plain" : "gg-dock"}>
        {KEYS.map((k) =>
          plain ? (
            <button key={k} className="gg-key" onClick={() => press(k)} aria-label={k === "⌫" ? "Sil" : k === "↵" ? "Tamam" : k}>{k}</button>
          ) : (
            <Button key={k} size="lg" className="gg-key" onClick={() => press(k)} aria-label={k === "⌫" ? "Sil" : k === "↵" ? "Tamam" : k}>{k}</Button>
          ),
        )}
      </div>
      {!plain && (
        <Sheet open={sheet} onOpenChange={setSheet} title="Araçlar" className="gg-sheet">
          <p>Örnek sayfa.</p>
        </Sheet>
      )}
    </main>
  );
}
