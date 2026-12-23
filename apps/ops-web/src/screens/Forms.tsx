"use client";
import { Card, CardHeader, Drawer, PageHeader, Skeleton, StatusBadge } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { DataTable, DetailList, type Column } from "@/components/data";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useCallback, useContext, useEffect, useRef, useState, type FormEvent } from "react";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { adminApi, isAdminApiError } from "@/lib/adminApi";
import {
  autoRouted,
  departmentLabel,
  formsSentence,
  mediaLine,
  newDepartments,
  seenLine,
  serviceLine,
  suggestionText,
  versionLine,
  type FormService,
  type FormsPage,
  type ImportResult,
  type MediaPlan,
  type ServiceLine,
  type Unmapped,
} from "@/lib/forms";
import { RefreshContext, type OpsError, type OpsState } from "@/lib/useOps";

type Note = { ok: boolean; text: string; detail?: string };
const failed = (e: unknown): Note =>
  isAdminApiError(e) ? { ok: false, text: e.serverMessage ?? "İşlem tamamlanamadı.", detail: e.detail ?? undefined } : { ok: false, text: "İşlem tamamlanamadı." };

function opsError(e: unknown): OpsError {
  if (isAdminApiError(e) && e.status === 0) return { code: "network", message: "Bağlantı kurulamadı.", retryable: true, source: "api", reason: "unreachable" };
  if (isAdminApiError(e)) return { code: e.code, message: e.serverMessage ?? "Beklenmeyen bir hata oluştu.", retryable: e.retryable, source: "api" };
  return { code: "internal", message: "Beklenmeyen bir hata oluştu.", retryable: true, source: "api" };
}

function useFormsPage() {
  const refreshToken = useContext(RefreshContext).token;
  const [state, setState] = useState<OpsState<FormsPage>>({ status: "loading" });
  const [nonce, setNonce] = useState(0);
  const hasData = useRef(false);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  useEffect(() => {
    const ctrl = new AbortController();
    if (!hasData.current) setState({ status: "loading" });
    adminApi
      .get<FormsPage>("/forms", ctrl.signal)
      .then((data) => {
        hasData.current = true;
        setState({ status: "ready", data: { source: "api", updated_at: new Date().toISOString(), data } });
      })
      .catch((e: unknown) => {
        if ((e as { name?: string }).name === "AbortError") return;
        hasData.current = false;
        setState({ status: "error", error: opsError(e) });
      });
    return () => ctrl.abort();
  }, [nonce, refreshToken]);
  return { ...state, reload } as OpsState<FormsPage> & { reload: () => void };
}

function Message({ note }: { note: Note | null }) {
  if (!note) return null;
  return (
    <div role="status">
      <p className={note.ok ? "ops-ok" : "ops-bad"}>{note.text}</p>
      {note.detail ? (
        <p className="ops-sub">
          Ayrıntı: <code>{note.detail}</code>
        </p>
      ) : null}
    </div>
  );
}

/**
 * Department examination forms (on-prem admin): upload the department-forms export, see each service code
 * with its question pack and form version, activate or roll back, change the pack, and confirm the clips a
 * newly active form still needs. No label or value of a form is logged; the source system's address is
 * dropped on import.
 */
/**
 * `part`: "forms" (Bölüm formları: the import, the media of a new form and each service code's versions) or
 * "routes" (Bölüm eşlemesi: the appointment service's departments, the departments found and the routing).
 */
export function FormsScreen({ part = "forms" }: { part?: "forms" | "routes" }) {
  const page = useFormsPage();
  const d = page.status === "ready" ? page.data.data : null;
  const [media, setMedia] = useState<MediaPlan[]>([]);
  // On-site spec C4: the upload opens in a side panel; the table stays in view.
  const [uploading, setUploading] = useState(false);
  const onPremOnly = page.status === "error" && (page.error.code === "not_found" || page.error.code === "http_404");
  const title = part === "routes" ? "Bölüm eşlemesi" : "Bölüm formları";
  // On-site spec C1, C4: a title, one line, one primary action; one stat strip; the table; upload in a side panel.
  return (
    <>
      <PageHeader
        className="ops-header"
        module="ops"
        title={title}
        subtitle={part === "routes" ? "Randevu servisinin bölümleri ve soru setlerine yönlendirilmesi" : "Yeni sürüm etkinleştirilene kadar kullanılmaz · formu olmayan bölüm genel muayene formuyla yazılır"}
        primaryAction={
          part === "forms" && d ? (
            <Button variant="primary" onClick={() => setUploading(true)} aria-haspopup="dialog">
              Form dosyası yükle
            </Button>
          ) : undefined
        }
      />
      <div className="onp-page onp-page--wide">
        {/* The forms page keeps its stat strip's room while it loads (#416: the table below never moves). */}
        {page.status === "loading" ? part === "forms" ? <StatsRoom /> : <Skeleton variant="card" label="Yükleniyor" /> : null}
        {page.status === "error" ? onPremOnly ? <p className="onp-notice">Bölüm formları yalnızca kurum içi kurulumun yönetim panelinden yönetilir.</p> : <OpsErrorBox error={page.error} onRetry={page.reload} /> : null}
        {d && part === "forms" ? (
          <dl className="ops-stat-strip onp-forms__stats">
            <div className="ops-stat">
              <dt className="ops-stat__label">Hizmet kodu</dt>
              <dd className="ops-stat__value">{fmtNumber(d.services.length)}</dd>
              <dd className="ops-stat__note">dışa aktarımdan</dd>
            </div>
            <div className="ops-stat">
              <dt className="ops-stat__label">Kendi formu etkin</dt>
              <dd className="ops-stat__value">{fmtNumber(d.services.filter((x) => x.active).length)}</dd>
              <dd className="ops-stat__note">diğerleri genel muayene formuyla</dd>
            </div>
            <div className="ops-stat">
              <dt className="ops-stat__label">Son yükleme</dt>
              <dd className="ops-stat__value ops-stat__value--sm">{d.last_import ? fmtDateTime(d.last_import.at) : "—"}</dd>
              <dd className="ops-stat__note">{d.last_import ? `${fmtNumber(d.last_import.summary.departments)} bölüm` : "yok"}</dd>
            </div>
          </dl>
        ) : null}
        {onPremOnly ? null : (
          <>
            {part === "forms" ? (
              <Drawer open={uploading} onClose={() => setUploading(false)} title="Form dosyası yükle" description="Bölüm formları dışa aktarımı (json)" className="ops-drawer">
                <ImportCard onDone={(plans) => (setMedia(plans), page.reload())} />
              </Drawer>
            ) : null}
            {part === "forms" && media.length ? <MediaCard plans={media} onDone={setMedia} /> : null}
            {part === "routes" && d ? <DiscoveredCard page={d} onDone={page.reload} /> : null}
            {part === "routes" && d ? <ServiceImportCard page={d} /> : null}
            {part === "routes" && d ? <RoutingCard page={d} onDone={page.reload} /> : null}
            {part === "forms" ? (
              <DataCard id="formlar" title="Hizmet kodları" meta={d ? formsSentence(d).map((x) => (typeof x === "string" ? x : x.text)).join("") : ""} state={page} skeleton="row">
                {(p) => <Services page={p} onDone={page.reload} onMedia={setMedia} />}
              </DataCard>
            ) : null}
          </>
        )}
      </div>
    </>
  );
}

/** The forms page's stat strip while it loads: the same three stats, their values unseen. */
function StatsRoom() {
  return (
    <dl className="ops-stat-strip onp-forms__stats" aria-busy="true" aria-label="Yükleniyor">
      {["Hizmet kodu", "Kendi formu etkin", "Son yükleme"].map((label) => (
        <div className="ops-stat" key={label}>
          <dt className="ops-stat__label">{label}</dt>
          <dd className="ops-stat__value" style={{ visibility: "hidden" }}>
            0
          </dd>
          <dd className="ops-stat__note" style={{ visibility: "hidden" }}>
            —
          </dd>
        </div>
      ))}
    </dl>
  );
}

function ImportCard({ onDone }: { onDone: (plans: MediaPlan[]) => void }) {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note | null>(null);
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const fields = new FormData(e.currentTarget);
    setBusy(true);
    setNote(null);
    try {
      const r = await adminApi.upload<ImportResult>("/forms/import", fields);
      setNote({
        ok: true,
        text: `${fmtNumber(r.departments)} bölüm okundu: ${fmtNumber(r.created.length)} yeni sürüm, ${fmtNumber(r.unchanged)} değişmedi, ${fmtNumber(r.activated.length)} etkinleştirildi.`,
      });
      onDone(r.media);
    } catch (err) {
      setNote(failed(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card as="section" aria-labelledby="form-yukle" className="ops-card glass-thick">
      <CardHeader label={<span role="heading" aria-level={3} id="form-yukle">Form dosyası yükle</span>} icon="inbox" tone="accent" meta="Bölüm formları dışa aktarımı (json); kaynak sistemin adresi alınmaz" />
      <form className="ops-form" onSubmit={submit} autoComplete="off" aria-labelledby="form-yukle">
        <label>
          Dosya
          <input name="file" type="file" accept=".json" required />
        </label>
        <label className="ops-check">
          <input name="activate" type="checkbox" value="true" defaultChecked />
          Yeni sürümleri hemen etkinleştir (eksik ses ve videolar planlanır)
        </label>
        <Button type="submit" variant="primary" loading={busy} disabled={busy}>
          Yükle
        </Button>
      </form>
      <Message note={note} />
    </Card>
  );
}

function MediaCard({ plans, onDone }: { plans: MediaPlan[]; onDone: (rest: MediaPlan[]) => void }) {
  const [note, setNote] = useState<Note | null>(null);
  const confirm = async (m: MediaPlan) => {
    try {
      await adminApi.post("/catalogue/media/regenerate", { confirm_token: m.quote?.confirm_token });
      setNote({ ok: true, text: "Üretim başlatıldı." });
      onDone(plans.filter((p) => p !== m));
    } catch (err) {
      setNote(failed(err));
    }
  };
  return (
    <Card as="section" aria-labelledby="form-medya" className="ops-card glass-thick">
      <CardHeader label={<span role="heading" aria-level={3} id="form-medya">Yeni formların sesleri ve videoları</span>} icon="info" tone="neutral" meta="Ücretli sağlayıcıda hiçbir şey onayınız olmadan üretilmez" />
      <ul>
        {plans.map((m) => (
          <li key={`${m.department}:${m.kind}`}>
            {mediaLine(m)}{" "}
            {m.state === "needs_confirm" && m.quote?.confirm_token ? (
              <Button variant="secondary" onClick={() => confirm(m)}>
                Onayla ve üret
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      <Message note={note} />
    </Card>
  );
}

/**
 * The appointment service's department list as the last `onvizitctl department-route import` placed it:
 * the departments that found their examination form, those without a form and those without a question pack
 * (they are interviewed with the general pack), and the imported forms no department of the list names.
 */
function ServiceImportCard({ page }: { page: FormsPage }) {
  const last = page.service_import;
  const list = (title: string, lines: ServiceLine[], label: string) =>
    lines.length ? (
      <details>
        <summary>
          {title}: {fmtNumber(lines.length)}
        </summary>
        <ul aria-label={label}>
          {lines.map((l) => (
            <li key={l.code}>{serviceLine(l, page.packs)}</li>
          ))}
        </ul>
      </details>
    ) : (
      <p className="ops-sub">
        {title}: yok
      </p>
    );
  return (
    <Card as="section" aria-labelledby="form-servisler" className="ops-card glass-thick">
      <CardHeader
        label={<span role="heading" aria-level={3} id="form-servisler">Randevu servisinin bölüm listesi</span>}
        icon="inbox"
        tone="neutral"
        meta={last ? `Son içe aktarım ${fmtDateTime(last.at)} (${last.by})` : "onvizitctl department-route import ile yüklenir"}
      />
      {last ? (
        <>
          <p>
            {fmtNumber(last.summary.rows)} bölümden {fmtNumber(last.summary.rows - last.summary.inactive)} tanesi kullanımda; {fmtNumber(last.summary.routes)} yönlendirme,{" "}
            {fmtNumber(last.summary.aliases)} ad eşlemesi yazıldı.
          </p>
          {last.summary.id_overlaps ? (
            <p className="onp-warning" role="note">
              Bölüm numaraları servis kodlarıyla çakışıyor: randevu servisinin numara alanını <code>appointments[].department.id</code> alanına eşleyin, kod alanına değil.
            </p>
          ) : null}
          {list("Formu bulunan", last.summary.matched, "Formu bulunan bölümler")}
          {list("Formu olmayan (genel muayene formu)", last.summary.without_form, "Formu olmayan bölümler")}
          {list("Soru seti olmayan (genel soru seti)", last.summary.without_pack, "Soru seti olmayan bölümler")}
          {last.summary.forms_without_service.length ? (
            <p className="ops-sub">
              Listede adı geçmeyen formlar: {last.summary.forms_without_service.map((f) => `${f.code}${f.name ? ` ${f.name}` : ""}`).join(", ")}
            </p>
          ) : null}
        </>
      ) : (
        <p className="ops-sub">Bölüm listesi henüz içe aktarılmadı. Sunucuda: onvizitctl department-route import LISTE.csv --dry-run</p>
      )}
    </Card>
  );
}

/**
 * Departments learnt from the appointment service's answers (no list from the hospital IT): the new ones
 * get the general set until they are mapped, with the suggested pack one click away; the ones mapped
 * automatically (their name is a pack's name or a known other name) can be taken back.
 */
function DiscoveredCard({ page, onDone }: { page: FormsPage; onDone: () => void }) {
  const [note, setNote] = useState<Note | null>(null);
  const fresh = newDepartments(page);
  const auto = autoRouted(page);
  const packName = (code: string) => page.packs.find((p) => p.code === code)?.name ?? code;
  const run = async (work: () => Promise<Note>) => {
    setNote(null);
    try {
      setNote(await work());
      onDone();
    } catch (e) {
      setNote(failed(e));
    }
  };
  const map = (key: string, label: string, department: string) =>
    run(async () => {
      await adminApi.post("/forms/discovered/map", { match_key: key, department });
      return { ok: true, text: `${label} artık ${packName(department)} soru setiyle görüşülür.` };
    });
  const revert = (key: string, label: string) =>
    run(async () => {
      await adminApi.post("/forms/discovered/revert", { match_key: key });
      return { ok: true, text: `${label} otomatik eşlemesi geri alındı; genel soru setiyle görüşülür.` };
    });
  if (!fresh.length && !auto.length) return null;
  return (
    <Card as="section" aria-labelledby="form-yeni-bolumler" className="ops-card glass-thick">
      <CardHeader
        label={<span role="heading" aria-level={3} id="form-yeni-bolumler">Yeni görülen bölümler</span>}
        icon="info"
        tone={fresh.length ? "orange" : "neutral"}
        meta="Randevu servisinin yanıtlarından öğrenildi; yalnızca bölüm kodu ve adı tutulur"
      />
      {fresh.length ? (
        <ul className="onp-fields" aria-label="Eşlenmemiş yeni bölümler">
          {fresh.map((d) => {
            const label = departmentLabel(d);
            const hint = suggestionText(d, page.packs);
            return (
              <li key={d.match_key}>
                <strong>{label}</strong> — {seenLine(d)}; şimdilik genel soru seti.{hint ? ` ${hint}.` : ""}{" "}
                {d.suggested && d.suggestion !== "none" ? (
                  <Button variant="primary" onClick={() => map(d.match_key, label, d.suggested!)}>
                    {`${packName(d.suggested)} ile eşle`}
                  </Button>
                ) : null}{" "}
                <select aria-label={`${label} soru seti`} defaultValue="" onChange={(e) => e.currentTarget.value && map(d.match_key, label, e.currentTarget.value)}>
                  <option value="">Başka soru seti seçin</option>
                  {page.packs.map((p) => (
                    <option key={p.code} value={p.code}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="ops-sub">Eşlenmemiş yeni bölüm yok.</p>
      )}
      {auto.length ? (
        <DataTable
          id="formlar-otomatik"
          title="Otomatik eşlenen bölümler"
          rows={auto}
          rowKey={(d) => d.match_key}
          noun="departments"
          csv={false}
          openLabel={(d) => departmentLabel(d)}
          columns={[
            { id: "department", header: "Bölüm", value: (d) => departmentLabel(d) },
            { id: "pack", header: "Soru seti", value: (d) => `${packName(d.routed_to!)} (otomatik)`, filter: "select" },
            {
              id: "action",
              header: "İşlem",
              sortable: false,
              csv: false,
              cell: (d) => (
                <div className="ops-actions">
                  <Button variant="secondary" onClick={() => revert(d.match_key, departmentLabel(d))}>
                    Geri al
                  </Button>
                </div>
              ),
            },
          ]}
          bulk={[
            {
              id: "revert",
              label: "Otomatik eşlemeyi geri al",
              confirm: true,
              run: async (rows) => {
                let ok = 0;
                for (const d of rows) {
                  try {
                    await adminApi.post("/forms/discovered/revert", { match_key: d.match_key });
                    ok += 1;
                  } catch {
                    // counted below
                  }
                }
                onDone();
                return { ok, failed: rows.length - ok };
              },
            },
          ]}
        />
      ) : null}
      <Message note={note} />
    </Card>
  );
}

/**
 * Departments as the appointment service sends them: the codes and names that reached the general pack in
 * the last 7 days (with counts), and the admin's aliases (a code or a name -> a pack). Matching already
 * ignores capitals and Turkish letters, "Polikliniği"/"Kliniği"/"Bölümü" and a numeric code's leading zeros.
 */
function RoutingCard({ page, onDone }: { page: FormsPage; onDone: () => void }) {
  const [note, setNote] = useState<Note | null>(null);
  const [label, setLabel] = useState("");
  const [pack, setPack] = useState(page.packs[0]?.code ?? "");
  const unmapped = page.unmapped ?? [];
  const aliases = page.aliases ?? [];
  const run = async (work: () => Promise<Note>) => {
    setNote(null);
    try {
      setNote(await work());
      onDone();
    } catch (e) {
      setNote(failed(e));
    }
  };
  const map = (text: string, department: string) =>
    run(async () => {
      await adminApi.put("/forms/aliases", { label: text, department });
      return { ok: true, text: `${text} artık ${department} soru setiyle görüşülür.` };
    });
  const remove = (text: string) =>
    run(async () => {
      await adminApi.post("/forms/aliases/remove", { label: text });
      return { ok: true, text: `${text} eşlemesi kaldırıldı.` };
    });
  const missLabel = (m: Unmapped) => departmentLabel(m);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (label.trim() && pack) void map(label.trim(), pack).then(() => setLabel(""));
  };
  return (
    <Card as="section" aria-labelledby="form-eslemeler" className="ops-card glass-thick">
      <CardHeader
        label={<span role="heading" aria-level={3} id="form-eslemeler">Randevu servisinden gelen bölümler</span>}
        icon="info"
        tone="neutral"
        meta="Büyük/küçük harf, Türkçe harfler, Polikliniği/Kliniği/Bölümü ve baştaki sıfırlar eşleşmede yok sayılır"
      />
      {unmapped.length ? (
        <div className="onp-warning" role="note" aria-label="Eşlenmemiş bölümler">
          <p>Son 7 günde eşlenemeyen ve genel soru setiyle görüşülen bölümler:</p>
          <ul>
            {unmapped.map((m) => (
              <li key={m.match_key}>
                {missLabel(m)}: {fmtNumber(m.count)} kez{" "}
                <select aria-label={`${missLabel(m)} soru seti`} defaultValue="" onChange={(e) => e.currentTarget.value && map(m.code || m.name, e.currentTarget.value)}>
                  <option value="">Soru seti seçin</option>
                  {page.packs.map((p) => (
                    <option key={p.code} value={p.code}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="ops-sub">Son 7 günde eşlenemeyen bölüm yok.</p>
      )}
      <DataTable
        id="formlar-eslemeler"
        title="Bölüm eşlemeleri"
        rows={aliases}
        rowKey={(a) => a.match_key}
        noun="mappings"
        openLabel={(a) => a.label}
        columns={[
          { id: "label", header: "Kod ya da ad", value: (a) => a.label },
          { id: "pack", header: "Soru seti", value: (a) => page.packs.find((p) => p.code === a.department)?.name ?? a.department, filter: "select" },
          {
            id: "action",
            header: "İşlem",
            sortable: false,
            csv: false,
            cell: (a) => (
              <div className="ops-actions">
                <Button variant="secondary" onClick={() => remove(a.label)}>
                  Kaldır
                </Button>
              </div>
            ),
          },
        ]}
        bulk={[
          {
            id: "remove",
            label: "Eşlemeleri kaldır",
            variant: "danger",
            confirm: true,
            run: async (rows) => {
              let ok = 0;
              for (const a of rows) {
                try {
                  await adminApi.post("/forms/aliases/remove", { label: a.label });
                  ok += 1;
                } catch {
                  // counted below
                }
              }
              onDone();
              return { ok, failed: rows.length - ok };
            },
          },
        ]}
      />
      <form className="ops-form" onSubmit={submit}>
        <label>
          Kod ya da ad
          <input value={label} maxLength={160} onChange={(e) => setLabel(e.currentTarget.value)} />
        </label>
        <label>
          Soru seti
          <select value={pack} onChange={(e) => setPack(e.currentTarget.value)}>
            {page.packs.map((p) => (
              <option key={p.code} value={p.code}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" variant="primary" disabled={!label.trim()}>
          Eşle
        </Button>
      </form>
      <Message note={note} />
    </Card>
  );
}

function Services({ page, onDone, onMedia }: { page: FormsPage; onDone: () => void; onMedia: (plans: MediaPlan[]) => void }) {
  const [note, setNote] = useState<Note | null>(null);
  const [bulkPack, setBulkPack] = useState(page.packs[0]?.code ?? "");
  // On-site spec C4: "yalnızca istisnalar", the codes that differ from the general case.
  const [onlyExceptions, setOnlyExceptions] = useState(false);
  const packName = (code: string | null) => (code ? (page.packs.find((p) => p.code === code)?.name ?? code) : "—");
  const run = async (work: () => Promise<Note>) => {
    setNote(null);
    try {
      setNote(await work());
      onDone();
    } catch (e) {
      setNote(failed(e));
    }
  };
  const activate = (s: FormService, version: string) =>
    run(async () => {
      const r = await adminApi.post<{ media: MediaPlan[] }>(`/forms/${encodeURIComponent(s.service_code)}/activate`, { version });
      onMedia(r.media);
      return { ok: true, text: `${s.service_code}: ${version} etkin.` };
    });
  const rollback = (s: FormService) =>
    run(async () => {
      const r = await adminApi.post<{ active: string | null }>(`/forms/${encodeURIComponent(s.service_code)}/rollback`);
      return { ok: true, text: `${s.service_code}: ${r.active ?? "genel muayene formu"} etkin.` };
    });
  const route = (s: FormService, department: string) =>
    run(async () => {
      await adminApi.put(`/forms/${encodeURIComponent(s.service_code)}/route`, { department });
      return { ok: true, text: `${s.service_code} artık ${department} soru setiyle görüşülür.` };
    });
  const newestOf = (s: FormService) => s.versions[s.versions.length - 1];
  const waiting = (s: FormService) => {
    const newest = newestOf(s);
    return newest !== undefined && newest.version !== s.active;
  };
  /** One request per row, in order; the count of those that went through and those refused. */
  const each = async (rows: FormService[], work: (s: FormService) => Promise<unknown>) => {
    let ok = 0;
    let bad = 0;
    const media: MediaPlan[] = [];
    for (const s of rows) {
      try {
        const r = (await work(s)) as { media?: MediaPlan[] } | undefined;
        if (r?.media) media.push(...r.media);
        ok += 1;
      } catch {
        bad += 1;
      }
    }
    if (media.length) onMedia(media);
    onDone();
    return { ok, failed: bad };
  };
  /** A code that is not the general case: its own form, a newer version waiting, another form's code, or no route. */
  const exception = (s: FormService) => s.active !== null || waiting(s) || s.department === null || Boolean(s.form_code && s.form_code !== s.service_code);
  const rows = onlyExceptions ? page.services.filter(exception) : page.services;
  const columns: Column<FormService>[] = [
    {
      id: "code",
      header: "Kod",
      value: (s) => s.service_code,
      cell: (s) => (
        <>
          {s.service_code}
          {s.service_id ? <span className="ops-sub"> / {s.service_id}</span> : null}
        </>
      ),
      nowrap: true,
    },
    {
      id: "name",
      header: "Hizmet",
      value: (s) => `${s.service_name}${s.form_code && s.form_code !== s.service_code ? ` (form ${s.form_code})` : ""}`,
      cell: (s) => (
        <>
          {s.service_name}
          {s.form_code && s.form_code !== s.service_code ? <span className="ops-sub"> (form {s.form_code})</span> : null}
        </>
      ),
      filter: "text",
      minWidth: "16ch",
    },
    {
      id: "pack",
      header: "Soru seti",
      value: (s) => packName(s.department),
      filter: "select",
      cell: (s) => (
        <select aria-label={`${s.service_code} soru seti`} value={s.department ?? ""} onChange={(e) => route(s, e.currentTarget.value)}>
          {page.packs.map((p) => (
            <option key={p.code} value={p.code}>
              {p.name}
            </option>
          ))}
        </select>
      ),
    },
    {
      id: "state",
      header: "Durum",
      value: (s) => (s.active ? "Kendi formu" : "Genel form"),
      filter: "select",
      cell: (s) => <StatusBadge status={s.active ? "ok" : "neutral"} label={s.active ?? "Genel form"} size="sm" />,
      nowrap: true,
    },
    {
      id: "form",
      header: "Form",
      value: (s) => {
        const active = s.versions.find((v) => v.version === s.active);
        return active ? versionLine(active) : "";
      },
      minWidth: "20ch",
    },
    {
      id: "actions",
      header: "İşlem",
      sortable: false,
      csv: false,
      cell: (s) => {
        const newest = newestOf(s);
        return (
          <div className="ops-actions">
            {newest && newest.version !== s.active ? (
              <Button variant="primary" onClick={() => activate(s, newest.version)}>
                {newest.version} etkinleştir
              </Button>
            ) : null}
            {s.active ? (
              <Button variant="secondary" onClick={() => rollback(s)}>
                Geri al
              </Button>
            ) : null}
          </div>
        );
      },
    },
  ];
  return (
    <>
      <DataTable
        id="formlar-hizmetler"
        title="Hizmet kodları"
        rows={rows}
        rowKey={(s) => s.service_code}
        columns={columns}
        noun="departments"
        openLabel={(s) => `${s.service_code} ${s.service_name}`}
        drawer={{
          title: (s) => s.service_name,
          description: (s) => `Hizmet kodu ${s.service_code}${s.service_id ? ` · bölüm numarası ${s.service_id}` : ""}`,
          body: (s) => <ServiceDetail service={s} packName={packName} />,
        }}
        toolbar={
          <>
          <label className="ops-check dt-inline">
            <input type="checkbox" checked={onlyExceptions} onChange={(e) => setOnlyExceptions(e.currentTarget.checked)} />
            Yalnızca istisnalar ({fmtNumber(page.services.filter(exception).length)})
          </label>
          <label className="dt-inline">
            <span className="dt-label">Toplu yönlendirme</span>
            <select value={bulkPack} onChange={(e) => setBulkPack(e.currentTarget.value)}>
              {page.packs.map((p) => (
                <option key={p.code} value={p.code}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          </>
        }
        bulk={[
          {
            id: "route",
            label: `${packName(bulkPack)} soru setine yönlendir`,
            confirm: true,
            enabled: () => bulkPack !== "",
            run: (rows) => each(rows, (s) => adminApi.put(`/forms/${encodeURIComponent(s.service_code)}/route`, { department: bulkPack })),
          },
          {
            id: "activate",
            label: "En yeni sürümü etkinleştir",
            confirm: true,
            enabled: (rows) => rows.some(waiting),
            run: (rows) => each(rows.filter(waiting), (s) => adminApi.post(`/forms/${encodeURIComponent(s.service_code)}/activate`, { version: newestOf(s)!.version })),
          },
        ]}
      />
      <Message note={note} />
    </>
  );
}

function ServiceDetail({ service: s, packName }: { service: FormService; packName: (code: string | null) => string }) {
  const active = s.versions.find((v) => v.version === s.active);
  return (
    <>
      <DetailList
        items={[
          ["Hizmet kodu", s.service_code],
          ["Bölüm numarası", s.service_id ?? ""],
          ["Form kodu", s.form_code && s.form_code !== s.service_code ? s.form_code : ""],
          ["Soru seti", packName(s.department)],
          ["Etkin form", s.active ?? "Genel muayene formu"],
          ["Etkin formun alanları", active ? versionLine(active) : ""],
        ]}
      />
      {s.versions.length ? (
        <section aria-label="Form sürümleri" className="dt-section">
          <h3 className="dt-section__title">Sürümler</h3>
          <ol className="dt-versions">
            {[...s.versions].reverse().map((v) => (
              <li key={v.version}>
                <strong>{v.version}</strong>
                {v.version === s.active ? " · etkin" : ""}
                <div className="ops-sub">
                  {fmtDateTime(v.created_at)} · {versionLine(v)}
                </div>
              </li>
            ))}
          </ol>
        </section>
      ) : (
        <p className="ops-sub">Bu hizmet kodu için yüklenmiş form yok; genel muayene formuyla yazılır.</p>
      )}
    </>
  );
}
