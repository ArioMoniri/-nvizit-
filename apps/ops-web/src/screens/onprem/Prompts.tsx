"use client";
/**
 * "İstemler": the model lanes' prompts and the video provider's prompts as versioned drafts
 * (`/admin/v1/prompts`). A draft is activated or an earlier version (or the shipped one) is brought back;
 * every change is recorded in the audit log. Prompts are not signed clinical text.
 */
import { Card, InlineError, PageHeader, Skeleton, StatusBadge } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime } from "@onvizit/ui/format";
import { useState } from "react";
import { adminRequest } from "@/lib/adminApi";
import { SETTINGS_WRITERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import { failText, useAdmin } from "./Connections";

type Item = { id: string; kind: "lane" | "video"; baseline_version: number; active_version: number; drafts: number };
type Version = { version: number; status: "draft" | "active" | "retired"; note: string; sha256: string; created_at: string; created_by: string; activated_at: string | null; text: string };
type Detail = { id: string; kind: string; baseline: { version: number; text: string }; active_version: number; versions: Version[] };

const KIND_TR = { lane: "Model", video: "Video" } as const;
const STATUS_TR = { draft: "Taslak", active: "Kullanımda", retired: "Eski" } as const;

export function PromptsScreen() {
  const session = useAdminSession();
  const canWrite = session.can(...SETTINGS_WRITERS);
  const [list, reloadList] = useAdmin<{ items: Item[] }>("/prompts");
  const [chosen, setChosen] = useState<string | null>(null);
  return (
    <>
      <PageHeader className="ops-header" module="ops" meta="Model ve video istemleri" title="İstemler" />
      <div className="onp-page">
        <p className="ops-lead">Bir istem taslak olarak düzenlenir, sonra kullanıma alınır; önceki bir sürüme ya da sürümle gelen istemlere her an dönülebilir. Model hizmeti etkin sürümü 15 saniye içinde okur. Her değişiklik denetim kaydına yazılır.</p>
        {list.status === "loading" ? <Skeleton variant="card" label="İstemler yükleniyor" /> : null}
        {list.status === "error" ? <InlineError reason={list.text} onRetry={reloadList} /> : null}
        {list.status === "ready" ? (
          <Card as="section" className="ops-card glass-thick" aria-labelledby="istemler-h">
            <h2 className="onp-group__title" id="istemler-h">
              İstemler
            </h2>
            <ul className="onp-fields">
              {list.data.items.map((p) => (
                <li key={p.id} className="onp-field ops-actions" data-search-anchor={`prompt:${p.id}`}>
                  <span className="onp-field__label">
                    {KIND_TR[p.kind]} · <code>{p.id}</code>
                  </span>
                  <span>
                    sürüm {p.active_version}
                    {p.active_version === p.baseline_version ? " (sürümle gelen)" : ""}
                    {p.drafts ? ` · ${p.drafts} taslak` : ""}
                  </span>
                  <Button variant="secondary" aria-expanded={chosen === p.id} onClick={() => setChosen(chosen === p.id ? null : p.id)}>
                    {chosen === p.id ? "Kapat" : "Aç"}
                  </Button>
                </li>
              ))}
            </ul>
          </Card>
        ) : null}
        {chosen ? <PromptDetail key={chosen} id={chosen} canWrite={canWrite} onChanged={reloadList} /> : null}
      </div>
    </>
  );
}

function PromptDetail({ id, canWrite, onChanged }: { id: string; canWrite: boolean; onChanged: () => void }) {
  const [load, reload] = useAdmin<Detail>(`/prompts/${id}`);
  const [text, setText] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const act = async (what: string, call: () => Promise<unknown>) => {
    setBusy(true);
    setNotice(null);
    try {
      await call();
      setNotice({ ok: true, text: what });
      reload();
      onChanged();
    } catch (e) {
      setNotice({ ok: false, text: failText(e) });
    } finally {
      setBusy(false);
    }
  };

  if (load.status === "loading") return <Skeleton variant="card" label="İstem yükleniyor" />;
  if (load.status === "error") return <InlineError reason={load.text} onRetry={reload} />;
  const d = load.data;
  const activeText = d.versions.find((v) => v.status === "active")?.text ?? d.baseline.text;
  const body = text ?? activeText;
  const activate = (version: number, label: string) => act(label, () => adminRequest("POST", `/prompts/${id}/activate`, { body: { version } }));
  return (
    <Card as="section" className="ops-card glass-thick" aria-labelledby="istem-h">
      <h2 className="onp-group__title" id="istem-h">
        <code>{d.id}</code> · kullanımdaki sürüm {d.active_version}
      </h2>
      {notice ? (
        <p className={notice.ok ? "onp-ok" : "onp-alert"} role={notice.ok ? "status" : "alert"}>
          {notice.text}
        </p>
      ) : null}
      <label className="onp-field__label" htmlFor="istem-metin">
        Metin
      </label>
      <textarea id="istem-metin" className="ov-input onp-prompt" rows={14} value={body} readOnly={!canWrite} onChange={(e) => setText(e.target.value)} />
      {canWrite ? (
        <div className="ops-actions">
          <input className="ov-input" aria-label="Değişiklik notu" placeholder="Değişiklik notu" maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button
            variant="secondary"
            disabled={busy || body.trim() === activeText.trim()}
            onClick={() =>
              void act("Taslak kaydedildi.", async () => {
                await adminRequest("POST", `/prompts/${id}/drafts`, { body: { text: body, note } });
                setText(null);
                setNote("");
              })
            }
          >
            Taslak olarak kaydet
          </Button>
          {d.active_version !== d.baseline.version ? (
            <Button variant="tertiary" disabled={busy} onClick={() => void activate(d.baseline.version, "Sürümle gelen isteme dönüldü.")}>
              Sürümle gelene dön
            </Button>
          ) : null}
        </div>
      ) : null}
      <h3 className="onp-group__title">Sürümler</h3>
      <ul className="onp-fields">
        {d.versions.map((v) => (
          <li key={v.version} className="onp-field ops-actions">
            <span>
              Sürüm {v.version} <StatusBadge status={v.status === "active" ? "ok" : v.status === "draft" ? "waiting" : "archive"} label={STATUS_TR[v.status]} size="sm" />
              {v.note ? ` · ${v.note}` : ""} · {fmtDateTime(v.created_at)}
            </span>
            {canWrite && v.status !== "active" ? (
              <Button variant="secondary" disabled={busy} onClick={() => void activate(v.version, `Sürüm ${v.version} kullanıma alındı.`)}>
                {v.status === "draft" ? "Kullanıma al" : "Bu sürüme dön"}
              </Button>
            ) : null}
            {canWrite && v.status === "draft" ? (
              <Button variant="tertiary" disabled={busy} onClick={() => void act("Taslak silindi.", () => adminRequest("DELETE", `/prompts/${id}/drafts/${v.version}`))}>
                Taslağı sil
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
    </Card>
  );
}
