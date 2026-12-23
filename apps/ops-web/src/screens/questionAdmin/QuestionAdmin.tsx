"use client";
import { Card, CardHeader, EmptyState, InlineError, PageHeader, SegmentedControl, Skeleton } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtNumber } from "@onvizit/ui/format";
import { useCallback, useEffect, useState } from "react";
import { adminApi, type SessionInfo } from "@/lib/adminApi";
import { changeCatalogue, codeOf, messageOf, type Departments } from "@/lib/catalogue";
import { roleLabel } from "@/lib/labels";
import type { AlertCounts, Alerts, Changes, Clips, DeltaResult, Structure, Tree } from "@/lib/questionAdmin";
import { useCatalogue, type Load } from "@/lib/useCatalogue";
import { AlertTiles, AlertsView } from "./AlertsView";
import { ChangesView } from "./ChangesView";
import { ClipsView } from "./ClipsView";
import { TreeView } from "./TreeView";

type View = "tree" | "changes" | "clips" | "alerts";
type Notice = { ok: boolean; text: string } | null;
const VIEWS = [
  { value: "tree" as const, label: "Soru ağacı" },
  { value: "changes" as const, label: "Değişiklikler ve imza" },
  { value: "clips" as const, label: "Klipler" },
  { value: "alerts" as const, label: "Uyarılar" },
];
/** Where each dashboard tile leads. */
const TILE_VIEW: Record<keyof AlertCounts, View> = { drafts: "alerts", check_failures: "alerts", outdated_clips: "clips", signed_since_kit: "alerts", deactivated: "alerts", unrouted: "alerts" };

/** Hands the browser a file to save (the clip request carried to a connected machine). */
function download(name: string, body: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(body)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Soru yönetimi: every department's questions and follow-ups as a tree, with their signed status, hashes
 * and clip status. Signed content is never edited in place: a change is a draft that a clinician signs. */
export function QuestionAdminScreen() {
  const [session, setSession] = useState<Load<SessionInfo>>({ status: "loading" });
  const [department, setDepartment] = useState<string | null>(null);
  const [language, setLanguage] = useState("tr");
  const [search, setSearch] = useState("");
  const [view, setView] = useState<View>("tree");
  const [nonce, setNonce] = useState(0);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);
  const reload = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    adminApi
      .currentSession()
      .then((data) => {
        setSession(data ? { status: "ready", data } : { status: "error", message: "Oturum yok.", code: "no_session" });
        const here = new URLSearchParams(window.location.search);
        if (here.get("department")) setDepartment(here.get("department"));
        const asked = here.get("view");
        if (asked === "changes" || asked === "clips" || asked === "alerts") setView(asked);
      })
      .catch((e: unknown) => setSession({ status: "error", message: messageOf(e), code: codeOf(e) }));
  }, []);

  const signedIn = session.status === "ready";
  const departments = useCatalogue<Departments>(signedIn ? "departments" : null, {}, nonce);
  const current = department ?? (departments.status === "ready" ? (departments.data.departments[0]?.code ?? null) : null);
  const tree = useCatalogue<Tree>(current ? `departments/${current}/tree` : null, { language, q: view === "tree" ? search : undefined }, nonce);
  const alerts = useCatalogue<Alerts>(signedIn ? "alerts" : null, {}, nonce);
  const clips = useCatalogue<Clips>(signedIn && view === "clips" ? "clips" : null, {}, nonce);
  const structure = useCatalogue<Structure>(current && view === "changes" ? `departments/${current}/structure` : null, {}, nonce);

  if (session.status !== "ready") {
    return (
      <>
        <PageHeader className="ops-header" module="ops" meta="Soru yönetimi" title="Soru yönetimi" />
        {session.status === "loading" ? (
          <Skeleton variant="card" label="Oturum denetleniyor" />
        ) : (
          <EmptyState icon="info" title="Soru yönetimi bu kurulumda açık değil" description="Bu sayfa hastane içi kurulumun yönetim panelinde, yönetici oturumuyla çalışır." />
        )}
      </>
    );
  }
  const { roles } = session.data;
  const act = async (work: () => Promise<string>) => {
    setBusy(true);
    setNotice(null);
    try {
      setNotice({ ok: true, text: await work() });
      reload();
    } catch (e) {
      setNotice({ ok: false, text: messageOf(e) });
    } finally {
      setBusy(false);
    }
  };
  const base = current ? `departments/${current}/structure` : "";
  const languages = departments.status === "ready" ? departments.data.languages : ["tr"];

  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        meta={`Soru yönetimi · ${roles.map(roleLabel).join(", ")}`}
        title="Soru yönetimi"
        subtitle="Her bölümün soruları, ek soruları, kırmızı bayrakları ve karar kuralları. İmzalı içerik yerinde değişmez: her değişiklik bir taslaktır ve klinisyen panelde imzalayana kadar hastaya ulaşmaz."
        primaryAction={
          <Button variant="secondary" onClick={reload}>
            Yenile
          </Button>
        }
      />
      {notice ? (
        <p role={notice.ok ? "status" : "alert"} className={notice.ok ? "ops-note ops-note--ok" : "ops-note ops-note--warn"}>
          {notice.text}
        </p>
      ) : null}
      {alerts.status === "ready" ? (
        <Card as="section" aria-label="Soru yönetimi özeti" className="ops-card glass-thick qa-dash">
          <CardHeader label="Takip" icon="bell" tone="accent" meta={alerts.data.total ? `${fmtNumber(alerts.data.total)} kayıt` : "Bekleyen bir şey yok"} />
          <AlertTiles alerts={alerts.data} href={(k) => `?view=${TILE_VIEW[k]}`} />
        </Card>
      ) : alerts.status === "loading" ? (
        // The summary's place while it loads: the catalogue under it never jumps down when it comes.
        <Card as="section" aria-label="Soru yönetimi özeti" className="ops-card glass-thick qa-dash qa-dash--wait">
          <CardHeader label="Takip" icon="bell" tone="accent" />
          <Skeleton variant="row" lines={2} label="Özet yükleniyor" />
        </Card>
      ) : null}
      <div className="ops-catalogue qa-layout">
        <Card as="nav" aria-label="Bölümler" className="ops-card glass-thick ops-catalogue__departments">
          <CardHeader label="Bölümler" icon="hospital" tone="accent" />
          {departments.status === "loading" ? <Skeleton variant="row" label="Bölümler yükleniyor" /> : null}
          {departments.status === "error" ? <InlineError reason={departments.message} onRetry={reload} /> : null}
          {departments.status === "ready" ? (
            <ul className="ops-catalogue__list">
              {departments.data.departments.map((d) => (
                <li key={d.code}>
                  <button
                    type="button"
                    className={d.code === current ? "ops-catalogue__dept is-active" : "ops-catalogue__dept"}
                    aria-current={d.code === current ? "true" : undefined}
                    onClick={() => setDepartment(d.code)}
                  >
                    <span>{d.name}</span>
                    <span className="ops-sub">
                      {fmtNumber(d.questions)} soru
                      {d.drafts_pending ? ` · ${fmtNumber(d.drafts_pending)} taslak` : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </Card>
        <div className="ops-catalogue__main">
          <SegmentedControl<View> label="Görünüm" options={VIEWS} value={view} onChange={setView} />
          {view === "alerts" ? <AlertsView alerts={alerts} onRetry={reload} /> : null}
          {view === "clips" ? (
            <ClipsView
              clips={clips}
              roles={roles}
              busy={busy}
              onRetry={reload}
              onExport={() =>
                act(async () => {
                  const body = await changeCatalogue<{ request_id: string; lines: unknown[] }>("POST", "clips/request", {});
                  download(`klip-talebi-${body.request_id.slice(0, 8)}.json`, body);
                  return `Klip talebi indirildi (${body.lines.length} satır). İnternet bağlantısı olan bilgisayarda betikle üretin.`;
                })
              }
              onImport={async (delta) => {
                let out: DeltaResult | null = null;
                await act(async () => {
                  out = await changeCatalogue<DeltaResult>("POST", "clips/delta", delta);
                  return `Medya paketi içe aktarıldı: ${out.accepted} dosya alındı, ${out.refused} geri çevrildi.`;
                });
                return out;
              }}
            />
          ) : null}
          {current && view === "changes" ? (
            <ChangesView
              structure={structure}
              tree={tree}
              roles={roles}
              busy={busy}
              onRetry={reload}
              onSave={(changes: Changes) =>
                act(async () => {
                  await changeCatalogue("PUT", `${base}/draft`, { changes });
                  return "Taslak kaydedildi. Klinisyen imzalayana kadar hastaya ulaşmaz.";
                })
              }
              onDiscard={() =>
                act(async () => {
                  await changeCatalogue("DELETE", `${base}/draft`);
                  return "Taslak silindi.";
                })
              }
              onSign={(sha) =>
                act(async () => {
                  await changeCatalogue("POST", `${base}/sign`, { revision_sha256: sha });
                  return "Revizyon imzalandı ve yürürlüğe girdi.";
                })
              }
              onRollback={() =>
                act(async () => {
                  await changeCatalogue("POST", `${base}/rollback`);
                  return "Önceki imzalı revizyona dönüldü.";
                })
              }
            />
          ) : null}
          {current && view === "tree" ? (
            <TreeView
              key={current}
              tree={tree}
              search={search}
              language={language}
              languages={languages}
              onSearch={setSearch}
              onLanguage={setLanguage}
              onRetry={reload}
              wordingHref={(dept, item) => `/sorular/?department=${encodeURIComponent(dept)}&item=${encodeURIComponent(item)}`}
            />
          ) : null}
        </div>
      </div>
    </>
  );
}
