"use client";
import { Card, CardHeader, Checkbox, Drawer, EmptyState, InlineError, PageHeader, Skeleton, StatusBadge, type Status } from "@onvizit/ui";
import { NavIcon } from "@/components/NavIcon";
import { Button, Tabs } from "@/components/ui";
import { MenuButton, MenuGroup, MenuItem } from "@/components/ui/Menu";
import { Segments } from "@/components/ui/Segments";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import {
  FILTER_TR,
  JOB_TR,
  KIND_TR,
  LANGUAGE_TR,
  PROVIDER_TR,
  QUALITY_TR,
  SECTION_TR,
  SPEAKER_TR,
  UPGRADE_TR,
  VIDEO_TR,
  VOICE_TR,
  can,
  changeCatalogue,
  codeOf,
  conditionTr,
  fieldTr,
  mediaUrl,
  messageOf,
  reasonTr,
  type Departments,
  type Filter,
  type Job,
  type MediaKind,
  type MissingVideos,
  type Providers,
  type QuestionDetail,
  type QuestionRow,
  type QuestionTable,
  type Quote,
  type TextEntry,
  failedLine,
  type FailedLines,
} from "@/lib/catalogue";
import { adminApi, type SessionInfo } from "@/lib/adminApi";
import { QuoteDialog } from "@/screens/QuoteDialog";
import { SignStep } from "@/screens/questionAdmin/SignStep";
import { AlertsView } from "@/screens/questionAdmin/AlertsView";
import { ChangesView } from "@/screens/questionAdmin/ChangesView";
import { ClipsView } from "@/screens/questionAdmin/ClipsView";
import { MediaBanners } from "@/screens/questionAdmin/MediaBanners";
import { useI18n } from "@/onprem/i18n";
import { FollowupRulesCard, RedRulesCard, TreeView } from "@/screens/questionAdmin/TreeView";
import type { Alerts, Changes, Clips, DeltaResult, MediaGaps, Structure, Tree } from "@/lib/questionAdmin";
import { roleLabel } from "@/lib/labels";
import { useCatalogue, type Load } from "@/lib/useCatalogue";

type Notice = { ok: boolean; text: string } | null;
type QuoteAsk = { kind: MediaKind; department?: string; language: string; keys?: string[]; stale_only?: boolean; upgrade?: boolean };
type Pending = { ask: QuoteAsk; quote: Quote };

const VOICE_STATUS: Record<string, Status> = { ready: "ok", stale: "waiting", missing: "neutral" };
const JOB_STATUS: Record<Job["status"], Status> = { queued: "neutral", running: "info", done: "ok", failed: "waiting" };
const FILTERS = (["all", "no_voice", "red_flag", "drafts_pending", "no_video"] as const).map((value) => ({ value, label: FILTER_TR[value] }));
/** The tabs of the merged page (on-site spec 7983156093 C3): Sorular with Soru yönetimi in one place. */
type Tab = "sorular" | "kirmizi" | "ek-bilgi" | "medya" | "imza";
const TABS: ReadonlyArray<{ value: Tab; label: string }> = [
  { value: "sorular", label: "Sorular" },
  { value: "kirmizi", label: "Kırmızı kurallar" },
  { value: "ek-bilgi", label: "Ek bilgi kuralları" },
  { value: "medya", label: "Ses ve video" },
  { value: "imza", label: "İmza ve geçmiş" },
];
const isTab = (v: string | null): v is Tab => TABS.some((t) => t.value === v);
/** On the pod nothing is bought (on-site P0): a regeneration is offered only where the pod's own server renders it. */
export const rendersOnPod = (providers: Load<Providers>, kind: MediaKind) => providers.status === "ready" && providers.data.reachable && providers.data[kind].selected === "on_prem";
const ON_PREM_MEDIA = "Eksik ses/video satırları kurum içi seslendirmeyle karşılanıyor; tam kit birleşik paketi getirir. Bulut üretimi bu kurulumda kapalıdır.";

/** Hands the browser a file to save (the clip request carried to a connected machine). */
function download(name: string, body: unknown) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(body)], { type: "application/json" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const JOB_POLL_MS = 3000;

/** Sorular (merged with Soru yönetimi, on-site spec C3): the departments with a search on the left; on the right,
 * tabs: Sorular (25 rows a page, an editor in a side panel), Kırmızı kurallar, Ek bilgi kuralları, Ses ve video,
 * İmza ve geçmiş; the header counts the changes waiting for a signature and the lines without a ready video.
 * Signed wording is shown as it is; a change is a draft until a clinical approver approves it. */
export function QuestionsScreen() {
  const [session, setSession] = useState<Load<SessionInfo>>({ status: "loading" });
  const [department, setDepartment] = useState<string | null>(null);
  const [language, setLanguage] = useState("tr");
  const [filter, setFilter] = useState<Filter | "all">("all");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [nonce, setNonce] = useState(0);
  const [notice, setNotice] = useState<Notice>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [deptQuery, setDeptQuery] = useState("");
  const [page, setPage] = useState(0);
  const [hidden, setHidden] = useState<Column[]>([]);
  const [tab, setTabState] = useState<Tab>("sorular");
  const [view, setView] = useState<"liste" | "agac">("liste");
  const [treeSearch, setTreeSearch] = useState("");
  const reload = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    // Without an admin session (the cloud console, or nobody signed in) the page says it is not open here.
    adminApi
      .currentSession()
      .then((data) => {
        setSession(data ? { status: "ready", data } : { status: "error", message: "Oturum yok.", code: "no_session" });
        // RB-57: `/sorular/?department=…&item=…` (from a line report) opens that line, to make its clip again.
        const here = new URLSearchParams(window.location.search);
        if (here.get("department")) setDepartment(here.get("department"));
        if (here.get("item")) setOpen(here.get("item"));
        if (isTab(here.get("sekme"))) setTabState(here.get("sekme") as Tab);
        if (here.get("gorunum") === "agac") setView("agac");
      })
      .catch((e: unknown) => setSession({ status: "error", message: messageOf(e), code: codeOf(e) }));
  }, []);

  const signedIn = session.status === "ready";
  const departments = useCatalogue<Departments>(signedIn ? "departments" : null, {}, nonce);
  const providers = useCatalogue<Providers>(signedIn ? "media/providers" : null, {}, nonce);
  const jobs = useCatalogue<{ jobs: Job[] }>(signedIn ? "media/jobs" : null, {}, nonce);
  const failed = useCatalogue<FailedLines>(signedIn ? "media/failed" : null, {}, nonce);
  const current = department ?? (departments.status === "ready" ? (departments.data.departments[0]?.code ?? null) : null);
  const table = useCatalogue<QuestionTable>(current ? `departments/${current}/questions` : null, { language, q: query, only: filter === "all" ? undefined : filter }, nonce);
  const detail = useCatalogue<QuestionDetail>(current && open ? `departments/${current}/questions/${open}` : null, { language }, nonce);
  const rules = tab === "kirmizi" || tab === "ek-bilgi" || tab === "imza" || (tab === "sorular" && view === "agac");
  const tree = useCatalogue<Tree>(current && rules ? `departments/${current}/tree` : null, { language, q: tab === "sorular" && view === "agac" ? treeSearch : undefined }, nonce);
  const structure = useCatalogue<Structure>(current && tab === "imza" ? `departments/${current}/structure` : null, {}, nonce);
  const clips = useCatalogue<Clips>(signedIn && tab === "medya" ? "clips" : null, {}, nonce);
  // The media banners (ONVIZIT_MEDIA_BANNERS): `{ enabled: false }` while the flag is off.
  const gaps = useCatalogue<MediaGaps>(signedIn && tab === "medya" ? "clips/gaps" : null, {}, nonce);
  const alerts = useCatalogue<Alerts>(signedIn ? "alerts" : null, {}, nonce);
  const missing = useCatalogue<MissingVideos>(signedIn ? "media/missing" : null, {}, nonce);
  const setTab = (next: Tab) => {
    setTabState(next);
    const q = new URLSearchParams(window.location.search);
    q.set("sekme", next);
    window.history.replaceState(window.history.state, "", `${window.location.pathname}?${q.toString()}`);
  };

  const running = jobs.status === "ready" && jobs.data.jobs.some((j) => j.status === "queued" || j.status === "running");
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(reload, JOB_POLL_MS);
    return () => window.clearInterval(id);
  }, [running, reload]);

  if (session.status !== "ready") {
    return (
      <>
        {/* The same header as the ready page while the session is checked (#416: nothing under it moves). */}
        <PageHeader
          className="ops-header"
          module="ops"
          meta="Soru kataloğu"
          title="Sorular"
          subtitle={QUESTIONS_SUBTITLE}
          primaryAction={
            session.status === "loading" ? (
              <div className="onp-head-tools">
                <HeadCounts waiting={null} noVideo={null} loading />
                <Button variant="secondary" icon={<NavIcon id="yenile" size={14} />} disabled>
                  Yenile
                </Button>
              </div>
            ) : undefined
          }
        />
        {session.status === "loading" ? (
          <Skeleton variant="card" label="Oturum denetleniyor" />
        ) : (
          <EmptyState icon="info" title="Soru kataloğu bu kurulumda açık değil" description="Bu sayfa hastane içi kurulumun yönetim panelinde, yönetici oturumuyla çalışır." />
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

  const askQuote = async (ask: QuoteAsk) => {
    setBusy(true);
    setNotice(null);
    try {
      setPending({ ask, quote: await changeCatalogue<Quote>("POST", "media/quote", ask) });
    } catch (e) {
      const text = codeOf(e) === "provider_unavailable" && ask.kind === "video" ? "Bağlı bir video sağlayıcısı yok: bu satırlar yalnızca sesle, genel görüntüyle sunulur." : messageOf(e);
      setNotice({ ok: false, text });
    } finally {
      setBusy(false);
    }
  };

  const confirmQuote = () => {
    const token = pending?.quote.confirm_token;
    if (!token) return;
    setPending(null);
    void act(async () => {
      await changeCatalogue<Job>("POST", "media/regenerate", { confirm_token: token });
      setSelected([]);
      return "Yenileme işi başlatıldı. Durumu aşağıdaki iş listesinden izleyebilirsiniz.";
    });
  };

  const rows = table.status === "ready" ? table.data.items : [];
  const languages = departments.status === "ready" ? departments.data.languages : ["tr"];
  const scope = current ? { department: current, language } : null;
  const deptName = table.status === "ready" ? table.data.department.name : (departments.status === "ready" ? departments.data.departments.find((d) => d.code === current)?.name : undefined) ?? "Sorular";
  const counts = table.status === "ready" ? table.data.counts : undefined;
  const allQuestions = departments.status === "ready" ? departments.data.departments.reduce((a, d) => a + d.questions, 0) : null;
  const shownDepts = departments.status === "ready" ? departments.data.departments.filter((d) => !deptQuery || fold(d.name).includes(fold(deptQuery))) : [];
  const pageRows = rows.slice(page * PAGE, page * PAGE + PAGE);
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const renderVoice = rendersOnPod(providers, "voice");
  const renderVideo = rendersOnPod(providers, "video");
  const mayRegenerate = can.regenerate(roles) && (renderVoice || renderVideo);
  const waiting = alerts.status === "ready" ? alerts.data.counts.drafts : null;
  const noVideo = missing.status === "ready" ? (missing.data.lines ?? missing.data.total) : null;
  const base = current ? `departments/${current}/structure` : "";
  const keysOf = (ids: string[]) => ids.map((i) => `item:${i}:text`);

  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        title="Sorular"
        subtitle={QUESTIONS_SUBTITLE}
        primaryAction={
          <div className="onp-head-tools">
            <HeadCounts waiting={waiting} noVideo={noVideo} loading={alerts.status === "loading" || missing.status === "loading"} />
            <Button variant="secondary" icon={<NavIcon id="yenile" size={14} />} onClick={reload}>
              Yenile
            </Button>
          </div>
        }
      />
      {notice ? (
        <p role={notice.ok ? "status" : "alert"} className={notice.ok ? "ops-note ops-note--ok" : "ops-note ops-note--warn"}>
          {notice.text}
        </p>
      ) : null}
      {pending ? <QuoteDialog quote={pending.quote} onConfirm={confirmQuote} onCancel={() => setPending(null)} /> : null}

      <div className="ops-catalogue onp-catalogue">
        <Card as="nav" aria-label="Bölümler" className="ops-card ops-catalogue__departments onp-depts">
          <label className="ops-search">
            <NavIcon id="ara" size={14} />
            <span className="ov-sr-only">Bölüm ara</span>
            <input type="search" placeholder="Bölüm ara" value={deptQuery} onChange={(e) => setDeptQuery(e.target.value)} />
          </label>
          {departments.status === "loading" ? <Skeleton variant="row" label="Bölümler yükleniyor" /> : null}
          {departments.status === "error" ? <InlineError reason={departments.message} onRetry={reload} /> : null}
          {departments.status === "ready" ? (
            <ul className="ops-catalogue__list onp-deplist">
              {shownDepts.map((d) => (
                <li key={d.code}>
                  <button
                    type="button"
                    className={d.code === current ? "ops-catalogue__dept is-active" : "ops-catalogue__dept"}
                    aria-current={d.code === current ? "true" : undefined}
                    onClick={() => {
                      setDepartment(d.code);
                      setSelected([]);
                      setOpen(null);
                      setPage(0);
                    }}
                  >
                    <span className="onp-deplist__name">{d.name}</span>{" "}
                    <span className="ops-mono onp-deplist__n">
                      {fmtNumber(d.questions)}
                      <span className="ov-sr-only">
                        {" "}
                        soru{d.drafts_pending ? `, ${fmtNumber(d.drafts_pending)} taslak` : ""}
                        {d.overlays ? `, ${fmtNumber(d.overlays)} onaylı değişiklik` : ""}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </Card>

        <div className="ops-catalogue__main">
          <Card as="section" aria-labelledby="q-dept-h" className="ops-card onp-qcard">
            <div className="ops-cardhead onp-qcard__head">
              <h2 className="ops-cardhead__title onp-qcard__title" id="q-dept-h">
                {deptName}
              </h2>
              {table.status === "ready" ? (
                <span className="ops-mono ops-muted">
                  {fmtNumber(counts?.all ?? rows.length)} soru · paket {table.data.department.pack_hash.slice(0, 7)}
                </span>
              ) : null}
              <label className="ops-cardhead__end">
                <span className="ov-sr-only">Dil</span>
                <select className="ov-input" value={language} onChange={(e) => setLanguage(e.target.value)}>
                  {languages.map((l) => (
                    <option key={l} value={l}>
                      {LANGUAGE_TR[l] ?? l}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {/* The provider line keeps its room while it loads (#416: the tools under it never move when it comes). */}
            {providers.status === "ready" ? <ProviderLine providers={providers.data} /> : providers.status === "loading" ? <ProviderRoom /> : null}
            <Tabs label="Sorular bölümleri" items={TABS} value={tab} onChange={setTab} className="onp-qtabs">
            {tab === "sorular" ? (
              <div className="onp-qview">
                <Segments<"liste" | "agac">
                  label="Görünüm"
                  options={[
                    { value: "liste", label: "Liste" },
                    { value: "agac", label: "Soru ağacı" },
                  ]}
                  value={view}
                  onChange={(v) => {
                    setView(v);
                    const q = new URLSearchParams(window.location.search);
                    if (v === "agac") q.set("gorunum", "agac");
                    else q.delete("gorunum");
                    window.history.replaceState(window.history.state, "", `${window.location.pathname}?${q.toString()}`);
                  }}
                />
              </div>
            ) : null}
            {tab === "sorular" && view === "agac" && current ? (
              <div className="onp-qpanel">
                <TreeView
                  key={current}
                  tree={tree}
                  search={treeSearch}
                  language={language}
                  languages={languages}
                  onSearch={setTreeSearch}
                  onLanguage={setLanguage}
                  onRetry={reload}
                  wordingHref={(dept, item) => `/sorular/?department=${encodeURIComponent(dept)}&item=${encodeURIComponent(item)}`}
                />
              </div>
            ) : null}
            {tab === "sorular" && view === "liste" ? (
            <>
            <div className="onp-qtools">
              <form
                className="ops-search onp-qtools__search"
                role="search"
                aria-label="Bu bölümde ara"
                onSubmit={(e) => {
                  e.preventDefault();
                  setQuery(search.trim());
                  setPage(0);
                }}
              >
                <NavIcon id="ara" size={14} />
                <input type="search" aria-label="Ara" placeholder="Ara" value={search} maxLength={120} onChange={(e) => setSearch(e.target.value)} />
              </form>
              <Segments<Filter | "all">
                label="Süzgeç"
                options={FILTERS.map((f) => ({ ...f, count: counts ? fmtNumber(counts[f.value]) : undefined }))}
                value={filter}
                onChange={(f) => {
                  setFilter(f);
                  setPage(0);
                }}
              />
              <div className="onp-qtools__end">
                <MenuButton label="Sütunlar" content={<><NavIcon id="sutunlar" size={14} /> Sütunlar</>}>
                  {OPTIONAL_COLUMNS.map((c) => (
                    <MenuItem key={c.id} checked={!hidden.includes(c.id)} onSelect={() => setHidden((h) => (h.includes(c.id) ? h.filter((x) => x !== c.id) : [...h, c.id]))}>
                      {c.label}
                    </MenuItem>
                  ))}
                </MenuButton>
                {scope && mayRegenerate ? (
                  <MenuButton label="Toplu işlem" content={<>Toplu işlem <NavIcon id="asagi" size={14} /></>}>
                    <>
                        <MenuGroup label="Seçilen">
                          {renderVoice ? (
                            <MenuItem disabled={busy || !selected.length} onSelect={() => void askQuote({ kind: "voice", ...scope, keys: keysOf(selected) })}>
                              <span className="ov-sr-only">Seçilenlerin: </span>Sesi yenile <span className="onp-menuitem__n">{fmtNumber(selected.length)}</span>
                            </MenuItem>
                          ) : null}
                          {renderVideo ? (
                            <MenuItem disabled={busy || !selected.length} onSelect={() => void askQuote({ kind: "video", ...scope, keys: keysOf(selected) })}>
                              <span className="ov-sr-only">Seçilenlerin: </span>Videoyu yenile <span className="onp-menuitem__n">{fmtNumber(selected.length)}</span>
                            </MenuItem>
                          ) : null}
                        </MenuGroup>
                        <MenuGroup label={deptName}>
                          {renderVoice ? (
                            <MenuItem disabled={busy} onSelect={() => void askQuote({ kind: "voice", ...scope, stale_only: true })}>
                              Eski sesleri yenile {counts ? <span className="onp-menuitem__n">{fmtNumber(counts.stale_media)}</span> : null}
                            </MenuItem>
                          ) : null}
                          {renderVideo ? (
                            <MenuItem disabled={busy} onSelect={() => void askQuote({ kind: "video", ...scope, stale_only: true })}>
                              Eksik videoları tamamla {counts ? <span className="onp-menuitem__n">{fmtNumber(counts.no_video)}</span> : null}
                            </MenuItem>
                          ) : null}
                          {/* Owner decision 110: the department's clips made below the chosen quality, quoted first. */}
                          {renderVoice ? (
                            <MenuItem disabled={busy} onSelect={() => void askQuote({ kind: "voice", ...scope, upgrade: true })}>
                              <span className="ov-sr-only">Bölümü: </span>
                              {UPGRADE_TR}
                            </MenuItem>
                          ) : null}
                        </MenuGroup>
                        {renderVoice ? (
                          <MenuGroup label="Tüm bölümler">
                            <MenuItem disabled={busy} onSelect={() => void askQuote({ kind: "voice", language: scope.language, upgrade: true })}>
                              <span className="ov-sr-only">Tüm bölümler: </span>
                              {UPGRADE_TR} {allQuestions !== null ? <span className="onp-menuitem__n">{fmtNumber(allQuestions)}</span> : null}
                            </MenuItem>
                          </MenuGroup>
                        ) : null}
                    </>
                  </MenuButton>
                ) : null}
              </div>
            </div>
            {selected.length ? (
              <section className="onp-selbar" aria-label="Seçim">
                <strong>{fmtNumber(selected.length)} seçili</strong>
                {scope && renderVoice && can.regenerate(roles) ? (
                  <button type="button" className="ops-linkbtn" disabled={busy} onClick={() => void askQuote({ kind: "voice", ...scope, keys: keysOf(selected) })}>
                    Sesi yenile
                  </button>
                ) : null}
                {scope && renderVideo && can.regenerate(roles) ? (
                  <button type="button" className="ops-linkbtn" disabled={busy} onClick={() => void askQuote({ kind: "video", ...scope, keys: keysOf(selected) })}>
                    Videoyu yenile
                  </button>
                ) : null}
                <button type="button" className="ops-linkbtn" onClick={() => setSelected([])}>
                  Seçimi kaldır
                </button>
              </section>
            ) : null}
            {table.status === "loading" ? <Skeleton variant="row" label="Sorular yükleniyor" /> : null}
            {table.status === "error" ? <InlineError reason={table.message} onRetry={reload} /> : null}
            {table.status === "ready" && !rows.length ? <EmptyState compact title="Bu süzgece uyan soru yok" description="Aramayı ya da süzgeci değiştirin." /> : null}
            {rows.length ? (
              <>
                <QuestionRows
                  rows={pageRows}
                  hidden={hidden}
                  selected={selected}
                  onToggle={(id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))}
                  onToggleAll={(on) => setSelected((s) => (on ? [...new Set([...s, ...pageRows.map((r) => r.item_id)])] : s.filter((x) => !pageRows.some((r) => r.item_id === x))))}
                  onOpen={setOpen}
                />
                <div className="onp-pager">
                  <span className="ops-mono ops-muted">
                    {fmtNumber(page * PAGE + 1)}–{fmtNumber(Math.min(rows.length, page * PAGE + PAGE))} / {fmtNumber(rows.length)}
                  </span>
                  <button type="button" className="onp-iconbtn" aria-label="Önceki sayfa" disabled={page === 0} onClick={() => setPage((n) => Math.max(0, n - 1))}>
                    <NavIcon id="geri" size={14} />
                  </button>
                  <button type="button" className="onp-iconbtn" aria-label="Sonraki sayfa" disabled={page >= pages - 1} onClick={() => setPage((n) => Math.min(pages - 1, n + 1))}>
                    <NavIcon id="ileri" size={14} />
                  </button>
                </div>
              </>
            ) : null}
            </>
            ) : null}
            {tab === "kirmizi" ? <TreePart tree={tree} onRetry={reload} render={(t) => <RedRulesCard t={t} />} /> : null}
            {tab === "ek-bilgi" ? <TreePart tree={tree} onRetry={reload} render={(t) => <FollowupRulesCard t={t} />} /> : null}
            {tab === "medya" ? (
              <div className="onp-qpanel">
                <p className="ops-sub onp-qcard__media">{ON_PREM_MEDIA}</p>
                <MediaBanners
                  gaps={gaps}
                  roles={roles}
                  busy={busy}
                  onRequest={(ask) =>
                    act(async () => {
                      const body = await changeCatalogue<{ request_id: string; lines: unknown[] }>("POST", "clips/request", ask);
                      const stem = ask.purpose === "lipsync" ? "video-talebi" : "video-kalite-talebi";
                      download(`${stem}-${body.request_id.slice(0, 8)}.json`, body);
                      return t("mediaBanner.requested", { n: body.lines.length });
                    })
                  }
                />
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
                <JobList jobs={jobs} onRetry={reload} />
              </div>
            ) : null}
            {tab === "imza" && current ? (
              <div className="onp-qpanel">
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
                <AlertsView alerts={alerts} onRetry={reload} />
              </div>
            ) : null}
            </Tabs>
          </Card>
          {/* Lines whose render failed and that still have no media (on-site report): kept in sight. */}
          <FailedList
            failed={failed}
            canRegenerate={can.regenerate(roles)}
            busy={busy}
            onRender={(g) => void askQuote({ kind: g.kind, department: g.department, language: g.language, keys: g.keys })}
          />
        </div>
      </div>

      <Drawer open={open !== null} onClose={() => setOpen(null)} title={detail.status === "ready" ? detail.data.item.label : "Soru"} description={open ?? undefined} className="ops-catalogue__drawer ops-drawer">
        {detail.status === "loading" ? <Skeleton variant="card" label="Soru yükleniyor" /> : null}
        {detail.status === "error" ? <InlineError reason={detail.message} onRetry={reload} /> : null}
        {detail.status === "ready" && scope ? (
          <QuestionDetailView
            renders={{ voice: renderVoice, video: renderVideo }}
            detail={detail.data}
            roles={roles}
            busy={busy}
            onSave={(t, text) =>
              act(async () => {
                await changeCatalogue("PUT", "drafts", { ...scope, key: t.key, text, base_sha256: t.signed_sha256 });
                return "Taslak kaydedildi. Onaylanana kadar hastaya gösterilmez.";
              })
            }
            onDiscard={(t) =>
              act(async () => {
                await changeCatalogue("DELETE", `drafts/${t.draft!.id}`);
                return "Taslak silindi.";
              })
            }
            onApprove={(t, redFlagAcknowledged) =>
              act(async () => {
                const ack = redFlagAcknowledged ? { red_flag_acknowledged: true } : {};
                await changeCatalogue("POST", `drafts/${t.draft!.id}/approve`, { text_sha256: t.draft!.text_sha256, ...ack });
                return "Metin onaylandı ve yürürlüğe girdi. Ses kaydı yenilenene kadar canlı seslendirilir.";
              })
            }
            onRollback={(t) =>
              act(async () => {
                await changeCatalogue("POST", "rollback", { ...scope, key: t.key });
                return "İmzalı metne dönüldü.";
              })
            }
            onRegenerate={(kind, t, upgrade) => void askQuote({ kind, ...scope, keys: [t.key], ...(upgrade ? { upgrade: true } : {}) })}
            onFollowups={(allowed) =>
              act(async () => {
                await changeCatalogue("PUT", "followups", { department: scope.department, item_id: detail.data.item.item_id, allowed });
                return allowed ? "Bu soru için canlı ek sorulara izin verildi." : "Bu soru için canlı ek sorular kapatıldı.";
              })
            }
          />
        ) : null}
      </Drawer>
    </>
  );
}

/** The header's two counts. While they load, their full line is held unseen (owner decision 190: a loading
 * placeholder is the size of what it stands for), so the header row wraps the same way before and after. */
function HeadCounts({ waiting, noVideo, loading }: { waiting: number | null; noVideo: number | null; loading: boolean }) {
  return (
    <span className="ops-mono ops-muted" aria-live="polite">
      {loading ? (
        <span aria-hidden="true" style={{ visibility: "hidden" }}>
          00 imza bekleyen · 00 satır hazır video yok
        </span>
      ) : (
        <>
          {waiting !== null ? `${fmtNumber(waiting)} imza bekleyen` : ""}
          {waiting !== null && noVideo !== null ? " · " : ""}
          {noVideo !== null ? `${fmtNumber(noVideo)} satır hazır video yok` : ""}
        </>
      )}
    </span>
  );
}

const QUESTIONS_SUBTITLE = "İmzalı metinler değişmez · panelde yapılan değişiklik klinik onaya kadar taslaktır ve hastaya gösterilmez";

/** The provider line's own height while it loads: the same line, its words unseen. */
function ProviderRoom() {
  return (
    <p className="ops-sub onp-qcard__media" aria-hidden="true" style={{ visibility: "hidden" }}>
      Ses · Video{" "}
      <span className="ops-linkbtn">Ayarlar</span>
    </p>
  );
}

function ProviderLine({ providers }: { providers: Providers }) {
  const part = (name: string, p: Providers["voice"]) => `${name}: ${PROVIDER_TR[p.selected] ?? p.selected}`;
  return (
    <p className="ops-sub onp-qcard__media" aria-label="Sağlayıcı durumu">
      {providers.reachable ? `${part("Ses", providers.voice)} · ${part("Video", providers.video)}` : "Ses servisine ulaşılamıyor; yenileme şu an yapılamaz."}
      {" · "}
      {ON_PREM_MEDIA}{" "}
      <a className="ops-linkbtn" href="/ayarlar/#bolum-sorular-medya">
        Ayarlar
      </a>
    </p>
  );
}

/** A rules tab: the department's tree once it is read. */
function TreePart({ tree, onRetry, render }: { tree: Load<Tree>; onRetry: () => void; render: (t: Tree) => ReactNode }) {
  if (tree.status === "loading") return <Skeleton variant="card" label="Kurallar yükleniyor" />;
  if (tree.status === "error") return <InlineError reason={tree.message} onRetry={onRetry} />;
  return <div className="onp-qpanel">{render(tree.data)}</div>;
}

const PAGE = 25;
type Column = "section" | "kind" | "text" | "video" | "followups";
const OPTIONAL_COLUMNS: ReadonlyArray<{ id: Column; label: string }> = [
  { id: "section", label: "Bölüm" },
  { id: "kind", label: "Tür" },
  { id: "text", label: "Taslak" },
  { id: "video", label: "Video" },
  { id: "followups", label: "Ek sorular" },
];
const VOICE_SHORT: Record<string, [string, string]> = { ready: ["Hazır", "ops-st"], stale: ["Eski", "ops-st ops-st--warn"], missing: ["Yok", "ops-st ops-st--off"] };
const fold = (v: string) => v.toLocaleLowerCase("tr").normalize("NFD").replace(/[\u0300-\u036f]/g, "");

function QuestionRows({ rows, hidden, selected, onToggle, onToggleAll, onOpen }: { rows: QuestionRow[]; hidden: ReadonlyArray<Column>; selected: string[]; onToggle: (id: string) => void; onToggleAll: (on: boolean) => void; onOpen: (id: string) => void }) {
  const show = (c: Column) => !hidden.includes(c);
  const all = rows.length > 0 && rows.every((r) => selected.includes(r.item_id));
  const some = rows.some((r) => selected.includes(r.item_id));
  return (
    <div className="ops-table-scroll onp-qscroll" role="region" aria-label="Sorular tablosu" tabIndex={0}>
      <table className="ops-table onp-qtable">
        <caption className="ops-visually-hidden">Sorular</caption>
        <thead>
          <tr>
            <th scope="col" className="onp-qtable__check">
              <label className="onp-check">
                <input
                  type="checkbox"
                  aria-label="Bu sayfadakilerin hepsini seç"
                  checked={all}
                  ref={(el) => {
                    if (el) el.indeterminate = some && !all;
                  }}
                  onChange={(e) => onToggleAll(e.currentTarget.checked)}
                />
              </label>
            </th>
            <th scope="col">Kimlik</th>
            <th scope="col">Soru</th>
            {show("section") ? <th scope="col" className="onp-qtable__opt">Bölüm</th> : null}
            {show("kind") ? <th scope="col" className="onp-qtable__opt onp-qtable__wide">Tür</th> : null}
            <th scope="col">Ses</th>
            {show("video") ? <th scope="col" className="onp-qtable__wide">Video</th> : null}
            {show("text") ? <th scope="col">Taslak</th> : null}
            {show("followups") ? <th scope="col" className="onp-qtable__wide">Ek sorular</th> : null}
            <th scope="col">
              <span className="ops-visually-hidden">Aç</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const on = selected.includes(r.item_id);
            const [voice, voiceClass] = VOICE_SHORT[r.voice] ?? ["—", "ops-st ops-st--off"];
            return (
              <tr key={r.item_id} className={on ? "is-selected" : undefined}>
                <td className="onp-qtable__check">
                  {/* The label around it is the 32 px target; the box itself is drawn at 16 px. */}
                  <label className="onp-check">
                    <input type="checkbox" aria-label={`Seç: ${r.label}`} checked={on} onChange={() => onToggle(r.item_id)} />
                  </label>
                </td>
                <td>
                  <span className="ops-mono ops-muted">{r.item_id}</span>
                </td>
                <th scope="row" className="onp-qtable__q">
                  <span className="onp-qtable__qwrap">
                    <span className="onp-qtable__text" title={`${r.label}: ${r.text}`}>
                      {r.text}
                    </span>
                    {r.red_flag ? <span className="ops-redmark">Kırmızı</span> : null}
                  </span>
                </th>
                {show("section") ? <td className="onp-qtable__opt">{SECTION_TR[r.section] ?? r.section}</td> : null}
                {show("kind") ? <td className="onp-qtable__opt onp-qtable__wide">{KIND_TR[r.kind] ?? r.kind}</td> : null}
                <td>
                  <span className={voiceClass}>{voice}</span>
                </td>
                {show("video") ? <td className="onp-qtable__wide">{VIDEO_TR[r.video]}</td> : null}
                {show("text") ? (
                  <td>
                    {r.drafts_pending ? (
                      <span className="ops-mono onp-warn" title="Taslak bekliyor">
                        {fmtNumber(r.drafts_pending)}
                        <span className="ov-sr-only"> taslak bekliyor</span>
                      </span>
                    ) : r.overlays ? (
                      <span className="ops-muted" title="Onaylı değişiklik">
                        onaylı<span className="ov-sr-only"> değişiklik</span>
                      </span>
                    ) : (
                      <span className="ops-muted" title="İmzalı metin">
                        —<span className="ov-sr-only">imzalı</span>
                      </span>
                    )}
                  </td>
                ) : null}
                {show("followups") ? (
                  <td className="onp-qtable__wide">
                    <span className="ops-mono">{fmtNumber(r.followups)}</span>
                    {r.live_followups ? "" : " · canlı kapalı"}
                  </td>
                ) : null}
                <td className="onp-eptable__go">
                  <button type="button" className="onp-chev" aria-label={`Aç: ${r.label}`} onClick={() => onOpen(r.item_id)}>
                    <NavIcon id="ileri" size={14} />
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

type DetailProps = {
  detail: QuestionDetail;
  roles: string[];
  busy: boolean;
  onSave: (t: TextEntry, text: string) => Promise<void>;
  onDiscard: (t: TextEntry) => Promise<void>;
  onApprove: (t: TextEntry, redFlagAcknowledged: boolean) => Promise<void>;
  onRollback: (t: TextEntry) => Promise<void>;
  onRegenerate: (kind: MediaKind, t: TextEntry, upgrade?: boolean) => void;
  onFollowups: (allowed: boolean) => Promise<void>;
  /** Which media the pod renders itself (on-site P0: nothing is bought, so only those are offered). */
  renders: { voice: boolean; video: boolean };
};

function QuestionDetailView({ detail, roles, busy, onSave, onDiscard, onApprove, onRollback, onRegenerate, onFollowups, renders }: DetailProps) {
  const { item, texts, followups } = detail;
  const [main, ...others] = [...texts].sort((a, b) => Number(b.field === "text") - Number(a.field === "text"));
  const actions = { roles, busy, onSave, onDiscard, onApprove, onRollback, onRegenerate, renders, redFlag: item.red_flag };
  return (
    <div className="ops-catalogue__detail">
      <p className="ops-sub">
        {LANGUAGE_TR[detail.language] ?? detail.language} · {item.kind} · {item.tier}
        {item.red_flag ? " · uyarı sorusu" : ""}
        {item.options.length ? ` · seçenek kodları: ${item.options.join(", ")}` : ""}
      </p>
      <p className="ops-sub">Kimlikler, kurallar, eşikler ve seçenek kodları imzalı pakettedir ve buradan değişmez; yalnızca metin düzenlenir.</p>
      {main ? <TextEditor key={`${detail.language}:${main.key}:${main.text_sha256}:${main.draft?.text_sha256 ?? ""}`} entry={main} {...actions} /> : null}
      {others.map((t) => (
        <details key={t.key} className="ops-catalogue__more">
          <summary>
            {fieldTr(t)}
            {t.draft ? " · taslak bekliyor" : t.state === "overlay" ? " · onaylı değişiklik" : ""}
          </summary>
          <TextEditor key={`${detail.language}:${t.key}:${t.text_sha256}:${t.draft?.text_sha256 ?? ""}`} entry={t} {...actions} />
        </details>
      ))}

      <section aria-label="Ek sorular" className="ops-catalogue__section">
        <h3>Ek sorular</h3>
        {followups.signed.length ? (
          <ul className="ops-diff">
            {followups.signed.map((f) => (
              <li key={f.trigger_id}>
                <p className="ops-sub">
                  İmzalı kural <code>{f.trigger_id}</code>: {conditionTr(f.when)}
                </p>
                {f.items.length ? (
                  <ul>
                    {f.items.map((i) => (
                      <li key={i.item_id}>
                        <strong>{i.label}</strong>: {i.text}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="ops-sub">Bu kural başka bir soru açmıyor.</p>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="ops-sub">Bu sorunun imzalı ek sorusu yok.</p>
        )}
        <Checkbox
          label="Canlı ek sorulara izin ver"
          description={followups.live.enabled ? "Model bu sorunun ardından kendi ek sorusunu sorabilir." : "Canlı ek sorular genel ayardan kapalı; bu anahtar açıldığında geçerli olur."}
          checked={followups.live.allowed}
          disabled={busy || !can.switchFollowups(roles)}
          onChange={(e) => void onFollowups(e.target.checked)}
        />
        {followups.live.recent.length ? (
          <ul>
            {followups.live.recent.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : (
          <p className="ops-sub">{followups.live.records_available ? "Bu soru için henüz canlı ek soru sorulmadı." : "Sorulan canlı ek soruların kaydı bu sürümde tutulmuyor."}</p>
        )}
      </section>
    </div>
  );
}

type EditorProps = Pick<DetailProps, "roles" | "busy" | "onSave" | "onDiscard" | "onApprove" | "onRollback" | "onRegenerate" | "renders"> & { entry: TextEntry; redFlag: boolean };

function TextEditor({ entry, roles, busy, onSave, onDiscard, onApprove, onRollback, onRegenerate, renders, redFlag }: EditorProps) {
  const [text, setText] = useState(entry.draft?.text ?? entry.text);
  const [signing, setSigning] = useState(false);
  const changed = text.trim() !== "" && text !== entry.text && text !== entry.draft?.text;
  const name = fieldTr(entry);
  return (
    <section aria-label={name} className="ops-catalogue__section">
      <h3>{name}</h3>
      {entry.state === "overlay" || entry.draft ? (
        <p className="ops-sub">
          İmzalı metin: <q>{entry.signed_text}</q>
        </p>
      ) : null}
      {entry.state === "overlay" ? (
        <p className="ops-sub">
          Yürürlükteki onaylı metin: <q>{entry.text}</q>
          {entry.signoff ? ` · ${roleLabel(entry.signoff.approver_role)} · ${fmtDateTime(entry.signoff.decided_at)}` : ""}
        </p>
      ) : null}
      {entry.draft ? (
        <p className="ops-sub">
          <StatusBadge status="waiting" label="Taslak: hastaya gösterilmez" size="sm" /> {roleLabel(entry.draft.author_role)} · {fmtDateTime(entry.draft.updated_at)}
          {entry.draft.stale ? " · imzalı metin değişti, bu taslak onaylanamaz" : ""}
        </p>
      ) : null}
      <div className="ops-form">
        <label>
          {name} ({can.edit(roles) ? "düzenle" : "salt okunur"})
          <textarea rows={3} maxLength={600} value={text} readOnly={!can.edit(roles)} onChange={(e) => setText(e.target.value)} />
        </label>
      </div>
      <div className="ops-actions">
        {can.edit(roles) ? (
          <Button variant="secondary" disabled={busy || !changed} onClick={() => void onSave(entry, text)}>
            Taslağı kaydet
          </Button>
        ) : null}
        {entry.draft && (can.edit(roles) || can.approve(roles)) ? (
          <Button variant="tertiary" disabled={busy} onClick={() => void onDiscard(entry)}>
            Taslağı sil
          </Button>
        ) : null}
        {entry.draft && can.approve(roles) ? (
          <Button variant="primary" disabled={busy || entry.draft.stale || signing} onClick={() => setSigning(true)}>
            Taslağı onayla
          </Button>
        ) : null}
        {entry.state === "overlay" && can.approve(roles) ? (
          <Button variant="tertiary" disabled={busy} onClick={() => void onRollback(entry)}>
            İmzalı metne dön
          </Button>
        ) : null}
      </div>
      {signing && entry.draft ? (
        <SignStep
          title={`İmza adımı: ${name}`}
          role={roleLabel("clinical_approver")}
          sha256={entry.draft.text_sha256}
          redFlag={redFlag}
          busy={busy}
          facts={[
            { label: "Taslağı yazan", value: `${roleLabel(entry.draft.author_role)} · ${fmtDateTime(entry.draft.updated_at)}` },
            { label: "İmzalı metnin özeti", value: <code>{entry.signed_sha256}</code> },
          ]}
          onCancel={() => setSigning(false)}
          onSign={(ack) => {
            setSigning(false);
            void onApprove(entry, ack);
          }}
        >
          <ul className="ops-diff">
            <li>
              <del>{entry.text}</del>
            </li>
            <li>
              <ins>{entry.draft.text}</ins>
            </li>
          </ul>
        </SignStep>
      ) : null}
      <MediaBlock entry={entry} canVoice={can.regenerate(roles) && renders.voice} canVideo={can.regenerate(roles) && renders.video} busy={busy} onRegenerate={onRegenerate} />
    </section>
  );
}

function MediaBlock({ entry, canVoice, canVideo, busy, onRegenerate }: { entry: TextEntry; canVoice: boolean; canVideo: boolean; busy: boolean; onRegenerate: (kind: MediaKind, t: TextEntry, upgrade?: boolean) => void }) {
  const { voice, video } = entry;
  const name = fieldTr(entry);
  const facts: ReactNode[] = [];
  // Owner decisions 103, 104: who speaks the line and through which provider (Vela: on the pod, off screen).
  if (voice.speaker) facts.push(<span key="who" data-speaker={voice.speaker}>Konuşan: {SPEAKER_TR[voice.speaker] ?? voice.speaker}</span>);
  if (voice.provider) facts.push(voice.source === "shipped" ? "kurulumla gelen kayıt" : (PROVIDER_TR[voice.provider] ?? voice.provider));
  if (voice.fingerprint) facts.push(<code key="fp">{voice.fingerprint}</code>);
  if (voice.duration_ms) facts.push(`${(voice.duration_ms / 1000).toFixed(1)} sn`);
  if (voice.rendered_at) facts.push(fmtDateTime(voice.rendered_at));
  if (voice.state === "ready") facts.push(`kalite: ${voice.quality ? (QUALITY_TR[voice.quality] ?? voice.quality) : "kayıtlı değil"}`);
  return (
    <div className="ops-catalogue__media">
      <div>
        <StatusBadge status={VOICE_STATUS[voice.state] ?? "neutral"} label={VOICE_TR[voice.state]} size="sm" />
        {voice.state === "ready" ? (
          // The clip of a signed or approved wording; it has no captions track because the text is on screen.
          <audio controls preload="none" src={mediaUrl("voice", voice.clip_sha256)} aria-label={`Ses kaydı: ${name}`} />
        ) : (
          <p className="ops-sub">{voice.state === "stale" ? "Metin değişti; eldeki kayıt eski metne ait. Yenilenene kadar bu satır canlı seslendirilir." : "Bu metnin ses kaydı yok; canlı seslendirilir."}</p>
        )}
        {facts.length ? (
          <p className="ops-sub">
            {facts.map((f, i) => (
              <span key={i}>
                {i ? " · " : ""}
                {f}
              </span>
            ))}
          </p>
        ) : null}
        {canVoice ? (
          <>
            <Button variant="tertiary" disabled={busy} onClick={() => onRegenerate("voice", entry)}>
              Sesi yenile
            </Button>
            {voice.state === "ready" ? (
              <Button variant="tertiary" disabled={busy} onClick={() => onRegenerate("voice", entry, true)}>
                {UPGRADE_TR}
              </Button>
            ) : null}
          </>
        ) : null}
      </div>
      <div>
        <StatusBadge status={video.state === "lip_sync" ? "ok" : video.state === "redo" ? "waiting" : "neutral"} label={VIDEO_TR[video.state]} size="sm" />
        {video.state === "redo" ? (
          // Owner decision 110: lip-synced to a clip since regenerated; the booth shows the listening pose.
          <p className="ops-sub">Ses daha yüksek kalitede yeniden üretildi; bu video eski sese göre yapıldığı için oynatılmıyor. Kiosk bu satırda dinleme duruşunu gösterir.</p>
        ) : video.state === "lip_sync" ? (
          <video controls muted playsInline preload="none" src={mediaUrl("video", video.clip_sha256)} aria-label={`Video: ${name}`} />
        ) : (
          <p className="ops-sub">
            {video.eligible === false ? "Seçenek metinleri için video üretilmez." : "Dudak eşlemeli video yok."} Kullanılan genel görüntü: <code>{video.plate}</code>
          </p>
        )}
        {canVideo && video.eligible !== false ? (
          <>
            <Button variant="tertiary" disabled={busy} onClick={() => onRegenerate("video", entry)}>
              Videoyu yenile
            </Button>
            {video.state === "lip_sync" ? (
              <Button variant="tertiary" disabled={busy} onClick={() => onRegenerate("video", entry, true)}>
                {UPGRADE_TR}
              </Button>
            ) : null}
          </>
        ) : null}
      </div>
    </div>
  );
}

/**
 * Lines whose last render failed (a provider's server error even after the retries, a timeout …) and that
 * still have no clip or video. They stay listed until rendered, so a big batch that hit a busy speech server
 * can be finished later from here; meanwhile the booth reads them live with the on-prem voice.
 */
function FailedList({
  failed,
  canRegenerate,
  busy,
  onRender,
}: {
  failed: Load<FailedLines>;
  canRegenerate: boolean;
  busy: boolean;
  onRender: (g: FailedLines["groups"][number]) => void;
}) {
  // Nothing failed, or an api without the list (an older pod): no card.
  if ((failed.status === "ready" && !failed.data.groups.length) || failed.status === "error") return null;
  return (
    <Card as="section" aria-label="Üretilemeyen satırlar" className="ops-card glass-thick">
      <CardHeader label="Üretilemeyen satırlar" icon="alert" tone="orange" meta={failed.status === "ready" ? `${fmtNumber(failed.data.total)} satır` : undefined} />
      {failed.status === "loading" ? <Skeleton variant="row" label="Üretilemeyen satırlar yükleniyor" /> : null}
      {failed.status === "ready" ? (
        <>
          <p className="ops-sub">Son üretimi başarısız olan ve hâlâ sesi ya da videosu olmayan satırlar. Yeniden üretilene kadar kabin bunları kurum içi sesle canlı okur.</p>
          <ul className="ops-catalogue__list">
            {failed.data.groups.map((g) => (
              <li key={`${g.kind}:${g.department}:${g.language}`} className="ops-actions">
                <span>
                  {g.kind === "voice" ? "Ses" : "Video"} · {g.department} · {LANGUAGE_TR[g.language] ?? g.language}: {failedLine(g)}
                  {g.last_job_at ? <span className="ops-sub"> · son deneme {fmtDateTime(g.last_job_at)}</span> : null}
                </span>
                {canRegenerate ? (
                  <Button variant="secondary" disabled={busy} onClick={() => onRender(g)}>
                    Yeniden üret
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </Card>
  );
}

function JobList({ jobs, onRetry }: { jobs: Load<{ jobs: Job[] }>; onRetry: () => void }) {
  return (
    <Card as="section" aria-label="Yenileme işleri" className="ops-card glass-thick">
      <CardHeader label="Yenileme işleri" icon="clock" tone="neutral" />
      {jobs.status === "loading" ? <Skeleton variant="row" label="İşler yükleniyor" /> : null}
      {jobs.status === "error" ? <InlineError reason={jobs.message} onRetry={onRetry} /> : null}
      {jobs.status === "ready" && !jobs.data.jobs.length ? <EmptyState compact title="Henüz yenileme işi yok" description="Bir sesi ya da videoyu yenilediğinizde iş burada görünür." /> : null}
      {jobs.status === "ready" && jobs.data.jobs.length ? (
        <div className="ops-table-scroll" role="region" aria-label="Yenileme işleri tablosu" tabIndex={0}>
          <table className="ops-table">
            <caption className="ops-visually-hidden">Yenileme işleri</caption>
            <thead>
              <tr>
                <th scope="col">Başlangıç</th>
                <th scope="col">Tür</th>
                <th scope="col">Sağlayıcı</th>
                <th scope="col">Durum</th>
                <th scope="col">Öğe</th>
              </tr>
            </thead>
            <tbody>
              {jobs.data.jobs.map((j) => (
                <tr key={j.id} data-search-anchor={`media_job:${j.id}`}>
                  <th scope="row">{fmtDateTime(j.created_at)}</th>
                  <td>{j.kind === "voice" ? "Ses" : "Video"}</td>
                  <td>
                    {PROVIDER_TR[j.provider] ?? j.provider}
                    {j.paid ? " (ücretli)" : ""}
                  </td>
                  <td>
                    <StatusBadge status={JOB_STATUS[j.status]} label={JOB_TR[j.status]} size="sm" />
                    {j.failure_reason ? <div className="ops-sub">{reasonTr(j.failure_reason)}</div> : null}
                  </td>
                  <td>
                    {fmtNumber(j.done_count)}/{fmtNumber(j.item_count)}
                    {j.failed_count ? ` · ${fmtNumber(j.failed_count)} başarısız: ${[...new Set(j.items.map((i) => reasonTr(i.reason)).filter(Boolean))].join(", ")}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </Card>
  );
}
