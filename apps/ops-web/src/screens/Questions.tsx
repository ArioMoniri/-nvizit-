"use client";
import { Card, CardHeader, Checkbox, Drawer, EmptyState, InlineError, PageHeader, SegmentedControl, Skeleton, StatusBadge, type Status } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import {
  FILTER_TR,
  JOB_TR,
  LANGUAGE_TR,
  PROVIDER_TR,
  QUALITY_TR,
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
import { roleLabel } from "@/lib/labels";
import { useCatalogue, type Load } from "@/lib/useCatalogue";

type Notice = { ok: boolean; text: string } | null;
type QuoteAsk = { kind: MediaKind; department?: string; language: string; keys?: string[]; stale_only?: boolean; upgrade?: boolean };
type Pending = { ask: QuoteAsk; quote: Quote };

const VOICE_STATUS: Record<string, Status> = { ready: "ok", stale: "waiting", missing: "neutral" };
const JOB_STATUS: Record<Job["status"], Status> = { queued: "neutral", running: "info", done: "ok", failed: "waiting" };
const FILTERS = (["all", "drafts_pending", "stale_media", "no_video"] as const).map((value) => ({ value, label: FILTER_TR[value] }));
const JOB_POLL_MS = 3000;

/** Sorular: every department's questions with their wording, voice clip, video and follow-ups. Signed
 * wording is shown as it is; a change is a draft until a clinical approver approves it. */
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
  const [busy, setBusy] = useState(false);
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

  const running = jobs.status === "ready" && jobs.data.jobs.some((j) => j.status === "queued" || j.status === "running");
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(reload, JOB_POLL_MS);
    return () => window.clearInterval(id);
  }, [running, reload]);

  if (session.status !== "ready") {
    return (
      <>
        <PageHeader className="ops-header" module="ops" meta="Soru kataloğu" title="Sorular" />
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

  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        meta={`Soru kataloğu · ${roles.map(roleLabel).join(", ")}`}
        title="Sorular"
        subtitle="İmzalı metinler değişmez. Panelde yapılan değişiklik taslaktır; klinik onaylayıcı onaylayana kadar hastaya gösterilmez ve okunmaz."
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
      {pending ? <QuoteDialog quote={pending.quote} onConfirm={confirmQuote} onCancel={() => setPending(null)} /> : null}

      <div className="ops-catalogue">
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
                    onClick={() => {
                      setDepartment(d.code);
                      setSelected([]);
                      setOpen(null);
                    }}
                  >
                    <span>{d.name}</span>
                    <span className="ops-sub">
                      {fmtNumber(d.questions)} soru
                      {d.drafts_pending ? ` · ${fmtNumber(d.drafts_pending)} taslak` : ""}
                      {d.overlays ? ` · ${fmtNumber(d.overlays)} onaylı değişiklik` : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </Card>

        <div className="ops-catalogue__main">
          <Card as="section" aria-label="Sorular" className="ops-card glass-thick">
            <CardHeader label={table.status === "ready" ? table.data.department.name : "Sorular"} icon="inbox" tone="accent" meta={table.status === "ready" ? `${fmtNumber(rows.length)} soru` : undefined} />
            <form
              className="ops-form ops-catalogue__toolbar"
              role="search"
              onSubmit={(e) => {
                e.preventDefault();
                setQuery(search.trim());
              }}
            >
              <label>
                Ara
                <input type="search" value={search} maxLength={120} onChange={(e) => setSearch(e.target.value)} placeholder="Soru metni, etiket ya da kimlik" />
              </label>
              <label>
                Dil
                <select value={language} onChange={(e) => setLanguage(e.target.value)}>
                  {languages.map((l) => (
                    <option key={l} value={l}>
                      {LANGUAGE_TR[l] ?? l}
                    </option>
                  ))}
                </select>
              </label>
              <Button type="submit" variant="secondary">
                Ara
              </Button>
            </form>
            <SegmentedControl<Filter | "all"> label="Süzgeç" options={FILTERS} value={filter} onChange={setFilter} />
            {providers.status === "ready" ? <ProviderLine providers={providers.data} /> : null}
            {scope && can.regenerate(roles) ? (
              <div className="ops-actions ops-catalogue__bulk">
                <Button variant="secondary" disabled={busy} onClick={() => void askQuote({ kind: "voice", ...scope, stale_only: true })}>
                  Eski sesleri yenile
                </Button>
                <Button variant="secondary" disabled={busy || !selected.length} onClick={() => void askQuote({ kind: "voice", ...scope, keys: selected.map((i) => `item:${i}:text`) })}>
                  Seçilenlerin sesini yenile
                </Button>
                <Button variant="secondary" disabled={busy || !selected.length} onClick={() => void askQuote({ kind: "video", ...scope, keys: selected.map((i) => `item:${i}:text`) })}>
                  Seçilenlerin videosunu yenile
                </Button>
                <Button variant="secondary" disabled={busy} onClick={() => void askQuote({ kind: "video", ...scope, stale_only: true })} data-search-anchor="action:complete-media">
                  Kalanları tamamla
                </Button>
                {/* Owner decision 110: the department's clips made below the chosen quality, quoted first. */}
                <Button variant="secondary" disabled={busy} onClick={() => void askQuote({ kind: "voice", ...scope, upgrade: true })}>
                  Bölümü: {UPGRADE_TR.toLocaleLowerCase("tr")}
                </Button>
                <Button variant="secondary" disabled={busy} onClick={() => void askQuote({ kind: "voice", language: scope.language, upgrade: true })}>
                  Tüm bölümler: {UPGRADE_TR.toLocaleLowerCase("tr")}
                </Button>
              </div>
            ) : null}
            {table.status === "loading" ? <Skeleton variant="row" label="Sorular yükleniyor" /> : null}
            {table.status === "error" ? <InlineError reason={table.message} onRetry={reload} /> : null}
            {table.status === "ready" && !rows.length ? <EmptyState compact title="Bu süzgece uyan soru yok" description="Aramayı ya da süzgeci değiştirin." /> : null}
            {rows.length ? (
              <QuestionRows
                rows={rows}
                selected={selected}
                onToggle={(id) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))}
                onOpen={setOpen}
              />
            ) : null}
          </Card>

          <FailedList
            failed={failed}
            canRegenerate={can.regenerate(roles)}
            busy={busy}
            onRender={(g) => void askQuote({ kind: g.kind, department: g.department, language: g.language, keys: g.keys })}
          />
          <JobList jobs={jobs} onRetry={reload} />
        </div>
      </div>

      <Drawer open={open !== null} onClose={() => setOpen(null)} title={detail.status === "ready" ? detail.data.item.label : "Soru"} description={open ?? undefined} className="ops-catalogue__drawer">
        {detail.status === "loading" ? <Skeleton variant="card" label="Soru yükleniyor" /> : null}
        {detail.status === "error" ? <InlineError reason={detail.message} onRetry={reload} /> : null}
        {detail.status === "ready" && scope ? (
          <QuestionDetailView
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

function ProviderLine({ providers }: { providers: Providers }) {
  const part = (name: string, p: Providers["voice"]) => `${name}: ${PROVIDER_TR[p.selected] ?? p.selected}`;
  return (
    <p className="ops-sub" aria-label="Sağlayıcı durumu">
      {providers.reachable ? `${part("Ses", providers.voice)} · ${part("Video", providers.video)}` : "Ses servisine ulaşılamıyor; yenileme şu an yapılamaz."}
      {providers.video.cloud.needs_vendor_details ? " · Bulut video sağlayıcısı bağlı değil (Ayarlar: anahtar ve dudak eşleme modeli)." : ""}
    </p>
  );
}

function QuestionRows({ rows, selected, onToggle, onOpen }: { rows: QuestionRow[]; selected: string[]; onToggle: (id: string) => void; onOpen: (id: string) => void }) {
  return (
    <div className="ops-table-scroll" role="region" aria-label="Sorular tablosu" tabIndex={0}>
      <table className="ops-table">
        <caption className="ops-visually-hidden">Sorular</caption>
        <thead>
          <tr>
            <th scope="col">
              <span className="ops-visually-hidden">Seç</span>
            </th>
            <th scope="col">Soru</th>
            <th scope="col">Metin</th>
            <th scope="col">Ses</th>
            <th scope="col">Video</th>
            <th scope="col">Ek sorular</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.item_id}>
              <td>
                <input type="checkbox" aria-label={`Seç: ${r.label}`} checked={selected.includes(r.item_id)} onChange={() => onToggle(r.item_id)} />
              </td>
              <th scope="row">
                <button type="button" className="ops-catalogue__open" onClick={() => onOpen(r.item_id)}>
                  {r.label}
                </button>
                <div className="ops-sub">{r.text}</div>
              </th>
              <td>
                {r.drafts_pending ? <StatusBadge status="waiting" label="Taslak bekliyor" size="sm" /> : r.overlays ? <StatusBadge status="info" label="Onaylı değişiklik" size="sm" /> : <StatusBadge status="neutral" label="İmzalı" size="sm" />}
              </td>
              <td>
                <StatusBadge status={VOICE_STATUS[r.voice] ?? "neutral"} label={VOICE_TR[r.voice]} size="sm" />
              </td>
              <td>{VIDEO_TR[r.video]}</td>
              <td>
                {fmtNumber(r.followups)}
                {r.live_followups ? "" : " · canlı kapalı"}
              </td>
            </tr>
          ))}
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
};

function QuestionDetailView({ detail, roles, busy, onSave, onDiscard, onApprove, onRollback, onRegenerate, onFollowups }: DetailProps) {
  const { item, texts, followups } = detail;
  const [main, ...others] = [...texts].sort((a, b) => Number(b.field === "text") - Number(a.field === "text"));
  const actions = { roles, busy, onSave, onDiscard, onApprove, onRollback, onRegenerate, redFlag: item.red_flag };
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

type EditorProps = Pick<DetailProps, "roles" | "busy" | "onSave" | "onDiscard" | "onApprove" | "onRollback" | "onRegenerate"> & { entry: TextEntry; redFlag: boolean };

function TextEditor({ entry, roles, busy, onSave, onDiscard, onApprove, onRollback, onRegenerate, redFlag }: EditorProps) {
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
      <MediaBlock entry={entry} canRegenerate={can.regenerate(roles)} busy={busy} onRegenerate={onRegenerate} />
    </section>
  );
}

function MediaBlock({ entry, canRegenerate, busy, onRegenerate }: { entry: TextEntry; canRegenerate: boolean; busy: boolean; onRegenerate: (kind: MediaKind, t: TextEntry, upgrade?: boolean) => void }) {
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
        {canRegenerate ? (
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
        {canRegenerate && video.eligible !== false ? (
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
