"use client";
import { Card, CardHeader, StatusBadge } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useCallback, useContext, useEffect, useRef, useState, type FormEvent } from "react";
import { DataTable, DetailList } from "@/components/data";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { adminApi, isAdminApiError } from "@/lib/adminApi";
import {
  checkBadge,
  checkReason,
  columnLabel,
  coverageText,
  enableBlocker,
  encodingLabel,
  icdSentence,
  importText,
  inferenceBadge,
  KIND_LABEL,
  rowsText,
  supplierLabel,
  versionName,
  type IcdKind,
  type IcdPage,
  type IcdVersion,
} from "@/lib/icd";
import { metaLine } from "@/lib/meta";
import { RefreshContext, type OpsError, type OpsState } from "@/lib/useOps";

type Note = { ok: boolean; text: string; detail?: string };
const failed = (e: unknown): Note =>
  isAdminApiError(e) ? { ok: false, text: e.serverMessage ?? "İşlem tamamlanamadı.", detail: e.detail ?? undefined } : { ok: false, text: "İşlem tamamlanamadı." };

function opsError(e: unknown): OpsError {
  if (isAdminApiError(e) && e.status === 0) return { code: "network", message: "Bağlantı kurulamadı.", retryable: true, source: "api", reason: "unreachable" };
  if (isAdminApiError(e)) return { code: e.code, message: e.serverMessage ?? "Beklenmeyen bir hata oluştu.", retryable: e.retryable, source: "api" };
  return { code: "internal", message: "Beklenmeyen bir hata oluştu.", retryable: true, source: "api" };
}

/** `GET /admin/v1/icd` through the panel's one admin client, in the shape the console's cards take. */
function useIcdPage() {
  const refreshToken = useContext(RefreshContext).token;
  const [state, setState] = useState<OpsState<IcdPage>>({ status: "loading" });
  const [nonce, setNonce] = useState(0);
  const hasData = useRef(false);
  const reload = useCallback(() => setNonce((n) => n + 1), []);

  useEffect(() => {
    const ctrl = new AbortController();
    if (!hasData.current) setState({ status: "loading" });
    adminApi
      .get<IcdPage>("/icd", ctrl.signal)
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

  return { ...state, reload } as OpsState<IcdPage> & { reload: () => void };
}

/**
 * ICD code tables (on-prem admin): which version is in use, importing the ICD-10 list, the ICD-11 list and
 * the map, activating or rolling back, the self-check, and the switch for the suggestions. Counts, hashes
 * and source statements only: no code title is shown or sent from here.
 */
export function IcdScreen() {
  const page = useIcdPage();
  const d = page.status === "ready" ? page.data.data : null;
  const active = d?.versions.find((v) => v.id === d.active) ?? null;
  const onPremOnly = page.status === "error" && (page.error.code === "not_found" || page.error.code === "http_404");

  return (
    <Screen
      title="ICD tabloları"
      meta={metaLine(page.status === "ready" ? page.data.updated_at : null, "Kod tabloları", d ? `${fmtNumber(d.versions.length)} sürüm` : null)}
      source={page.status === "ready" ? page.data : null}
      focal={
        page.status === "error"
          ? {
              state: "error",
              error: onPremOnly ? (
                <p>ICD tabloları yalnızca kurum içi kurulumun yönetim panelinden yönetilir; bu ortamda böyle bir sayfa yok.</p>
              ) : (
                <OpsErrorBox error={page.error} onRetry={page.reload} />
              ),
            }
          : d
            ? {
                state: "ready",
                label: "Etkin tablo",
                icon: "platform",
                sentence: icdSentence(d),
                kpis: [
                  { label: "ICD-11", value: active ? rowsText(active, "icd11") : "—", context: active?.editions.icd11 ?? "liste yok" },
                  { label: "ICD-10", value: active ? rowsText(active, "icd10") : "—", context: active?.editions.icd10 ?? "liste yüklenmedi" },
                  { label: "Eşleme", value: active?.map?.coverage != null ? coverageText(active.map).split(" ")[0]! : "—", context: active ? coverageText(active.map) : "—" },
                ],
              }
            : { state: "loading" }
      }
    >
      {onPremOnly ? null : (
        <>
          <DataCard id="durum" title="Durum ve öneri anahtarı" meta="Öneriler yalnızca hekime gösterilir; her biri hekim onayı gerektirir" state={page} skeleton="row">
            {(p) => <StatusPanel page={p} onDone={page.reload} />}
          </DataCard>
          <DataCard id="surumler" title="Tablo sürümleri" meta="Yeni sürüm, etkinleştirilene kadar kullanılmaz" state={page} skeleton="row">
            {(p) => <Versions page={p} onDone={page.reload} />}
          </DataCard>
          {d ? <ImportCard page={d} onDone={page.reload} /> : null}
          {d ? (
            <Card as="section" aria-labelledby="who-atif" className="ops-card glass-thick">
              <CardHeader label={<span role="heading" aria-level={3} id="who-atif">ICD-11 kaynağı ve lisansı</span>} icon="info" tone="neutral" />
              <p className="ops-sub">{d.who.citation}</p>
              <p className="ops-sub">
                <a href={d.who.licence_url} rel="noreferrer noopener" target="_blank">
                  Lisans koşulları (WHO, CC BY-ND 3.0 IGO)
                </a>
                . ICD-11 kodları her yerde başlığı ve WHO URI&apos;siyle birlikte saklanır ve iletilir; başlıklar değiştirilmez. WHO bu ürünü onaylamaz ve ürünle bağlantılı değildir.
              </p>
            </Card>
          ) : null}
        </>
      )}
    </Screen>
  );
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

function StatusPanel({ page, onDone }: { page: IcdPage; onDone: () => void }) {
  const [busy, setBusy] = useState<"check" | "switch" | null>(null);
  const [note, setNote] = useState<Note | null>(null);
  const tables = inferenceBadge(page.inference, page.active !== null);
  const check = checkBadge(page.inference);
  const blocker = enableBlocker(page);
  const checkCode = page.inference.in_sync ? page.inference.status?.self_check?.code : null;

  const run = async (what: "check" | "switch", work: () => Promise<Note>) => {
    setBusy(what);
    setNote(null);
    try {
      setNote(await work());
      onDone();
    } catch (e) {
      setNote(failed(e));
    } finally {
      setBusy(null);
    }
  };

  const selfCheck = () =>
    run("check", async () => {
      const r = await adminApi.post<{ self_check: { state: string; code: string | null } }>("/icd/self-check");
      return r.self_check.state === "passed"
        ? { ok: true, text: "Öz denetim geçti." }
        : { ok: false, text: `Öz denetim başarısız. ${checkReason(r.self_check.code)}`, detail: r.self_check.code ?? undefined };
    });

  const setEnabled = (value: boolean) =>
    run("switch", async () => {
      await adminApi.settings.write("icd.enabled", value, page.settings_version);
      return { ok: true, text: value ? "ICD önerileri açıldı." : "ICD önerileri kapatıldı." };
    });

  return (
    <>
      <dl className="ops-kv">
        <dt>Çıkarım servisi</dt>
        <dd>
          <StatusBadge status={tables.status} label={tables.label} size="sm" />
        </dd>
        <dt>Öz denetim</dt>
        <dd>
          <StatusBadge status={check.status} label={check.label} size="sm" />
          {checkCode ? <span className="ops-sub"> {checkReason(checkCode)}</span> : null}
        </dd>
        <dt>ICD önerileri</dt>
        <dd>
          <StatusBadge status={page.enabled ? "ok" : "neutral"} label={page.enabled ? "Açık" : "Kapalı"} size="sm" />
        </dd>
      </dl>
      <p className="ops-sub">Öz denetim, uydurma bir vakayla etkin tabloları ve modeli bir kez dener; hasta verisi kullanılmaz. Başka bir sürüm etkinleştirildiğinde öneriler kapanır ve öz denetim yeniden gerekir.</p>
      <div className="ops-actions">
        <Button variant="secondary" loading={busy === "check"} disabled={busy !== null || !page.active} onClick={selfCheck}>
          Öz denetimi çalıştır
        </Button>
        {page.enabled ? (
          <Button variant="secondary" loading={busy === "switch"} disabled={busy !== null} onClick={() => setEnabled(false)}>
            Önerileri kapat
          </Button>
        ) : (
          <Button variant="primary" loading={busy === "switch"} disabled={busy !== null || blocker !== ""} aria-describedby={blocker ? "icd-engel" : undefined} onClick={() => setEnabled(true)}>
            Önerileri aç
          </Button>
        )}
      </div>
      {!page.enabled && blocker ? (
        <p className="ops-sub" id="icd-engel">
          Açılamaz: {blocker}
        </p>
      ) : null}
      <Message note={note} />
    </>
  );
}

function sourceLine(v: IcdVersion): string {
  const kind: IcdKind = v.changed ?? "icd11";
  const part = v.parts[kind];
  if (!part) return "—";
  return `${part.statement.publisher} · ${supplierLabel(part.statement.supplied_by)}`;
}

/** A version that can be deleted: not the built-in one, not the one in use. */
const deletable = (v: IcdVersion) => !v.builtin && v.state !== "active";

function VersionDetail({ version: v }: { version: IcdVersion }) {
  const parts = (Object.keys(KIND_LABEL) as IcdKind[]).filter((k) => v.parts[k]);
  return (
    <>
      <DetailList
        items={[
          ["Kimlik", <code key="id">{v.id}</code>],
          ["Oluşturulma", v.created_at ? fmtDateTime(v.created_at) : "kurulumla gelir"],
          ["Temel sürüm", v.base ? (v.base === "builtin" ? "Yerleşik" : v.base) : ""],
          ["ICD-10", `${rowsText(v, "icd10")}${v.editions.icd10 ? ` · ${v.editions.icd10}` : ""}`],
          ["ICD-11", `${rowsText(v, "icd11")}${v.editions.icd11 ? ` · ${v.editions.icd11}` : ""}`],
          ["Eşleme", coverageText(v.map)],
          ["Taraf bilgisi gereken", v.needs_side.icd10 || v.needs_side.icd11 ? `ICD-10: ${fmtNumber(v.needs_side.icd10)} · ICD-11: ${fmtNumber(v.needs_side.icd11)}` : ""],
          ["Deneme sürümü", v.synthetic ? "Evet, yalnızca deneme" : ""],
          ["Bildirim özeti", <code key="sha">{v.manifest_sha256.slice(0, 16)}…</code>],
        ]}
      />
      {parts.map((k) => {
        const part = v.parts[k]!;
        return (
          <section key={k} className="dt-section" aria-label={`${KIND_LABEL[k]} kaynağı`}>
            <h3 className="dt-section__title">{KIND_LABEL[k]}</h3>
            <DetailList
              items={[
                ["Sürüm adı", part.edition],
                ["Yayıncı", part.statement.publisher],
                ["Yayın", part.statement.release],
                ["Lisans", part.statement.licence],
                ["Sağlayan", supplierLabel(part.statement.supplied_by)],
                ["Satır", fmtNumber(part.rows)],
              ]}
            />
          </section>
        );
      })}
    </>
  );
}

function Versions({ page, onDone }: { page: IcdPage; onDone: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<Note | null>(null);

  const act = async (key: string, work: () => Promise<Note>) => {
    setBusy(key);
    setNote(null);
    try {
      setNote(await work());
      onDone();
    } catch (e) {
      setNote(failed(e));
    } finally {
      setBusy(null);
    }
  };
  const switchedOff = (r: { enabled_switched_off: boolean }) => (r.enabled_switched_off ? " ICD önerileri kapatıldı; öz denetimi yeniden çalıştırın." : " Öz denetimi yeniden çalıştırın.");
  const activate = (v: IcdVersion) =>
    act(`a:${v.id}`, async () => {
      const r = await adminApi.post<{ enabled_switched_off: boolean }>(`/icd/versions/${encodeURIComponent(v.id)}/activate`);
      return { ok: true, text: `${versionName(v)} etkinleştirildi.${switchedOff(r)}` };
    });
  const remove = (v: IcdVersion) =>
    act(`d:${v.id}`, async () => {
      await adminApi.delete(`/icd/versions/${encodeURIComponent(v.id)}`);
      return { ok: true, text: `${v.id} silindi.` };
    });
  const rollback = () =>
    act("rollback", async () => {
      const r = await adminApi.post<{ active: string; enabled_switched_off: boolean }>("/icd/rollback");
      return { ok: true, text: `Önceki sürüme dönüldü: ${r.active === "builtin" ? "Yerleşik (WHO ICD-11)" : r.active}.${switchedOff(r)}` };
    });

  if (!page.versions.length) return <p>Henüz bir tablo sürümü yok. Aşağıdan bir ICD-11 listesi yükleyin.</p>;

  return (
    <>
      <DataTable
        id="icd-surumler"
        title="Tablo sürümleri"
        rows={page.versions}
        rowKey={(v) => v.id}
        noun="versions"
        openLabel={(v) => versionName(v)}
        columns={[
          {
            id: "version",
            header: "Sürüm",
            value: (v) => versionName(v),
            sortValue: (v) => v.created_at ?? "",
            sub: (v) =>
              `${v.created_at ? `${fmtDateTime(v.created_at)} · ` : ""}${v.changed ? `${KIND_LABEL[v.changed]} değişti${v.base ? ` (temel: ${v.base === "builtin" ? "yerleşik" : v.base})` : ""}` : "kurulumla gelir"}`,
          },
          {
            id: "state",
            header: "Durum",
            value: (v) => (v.state === "active" ? "Etkin" : "Hazır"),
            filter: "select",
            cell: (v) => (
              <>
                <StatusBadge status={v.state === "active" ? "ok" : "neutral"} label={v.state === "active" ? "Etkin" : "Hazır"} size="sm" />
                {v.synthetic ? <div className="ops-sub">Yalnızca deneme</div> : null}
              </>
            ),
          },
          { id: "icd10", header: "ICD-10", value: (v) => rowsText(v, "icd10"), sortValue: (v) => v.rows.icd10 ?? null, sub: (v) => v.editions.icd10 },
          { id: "icd11", header: "ICD-11", value: (v) => rowsText(v, "icd11"), sortValue: (v) => v.rows.icd11 ?? null, sub: (v) => v.editions.icd11 },
          { id: "map", header: "Eşleme kapsamı", value: (v) => coverageText(v.map), sortValue: (v) => v.map?.coverage ?? null },
          { id: "source", header: "Kaynak", value: (v) => sourceLine(v), filter: "text" },
          {
            id: "actions",
            header: "İşlem",
            sortable: false,
            csv: false,
            cell: (v) =>
              v.state === "active" ? null : (
                <div className="ops-actions">
                  <Button variant="secondary" loading={busy === `a:${v.id}`} disabled={busy !== null} onClick={() => activate(v)}>
                    Etkinleştir
                    <span className="ops-visually-hidden">: {versionName(v)}</span>
                  </Button>
                  {v.builtin ? null : (
                    <Button variant="tertiary" loading={busy === `d:${v.id}`} disabled={busy !== null} onClick={() => remove(v)}>
                      Sil
                      <span className="ops-visually-hidden">: {v.id}</span>
                    </Button>
                  )}
                </div>
              ),
          },
        ]}
        drawer={{
          title: (v) => versionName(v),
          description: (v) => (v.state === "active" ? "Etkin sürüm" : "Hazır; etkinleştirilene kadar kullanılmaz"),
          body: (v) => <VersionDetail version={v} />,
        }}
        bulk={[
          {
            id: "delete",
            label: "Seçilen sürümleri sil",
            variant: "danger",
            confirm: true,
            enabled: (rows) => rows.some(deletable),
            run: async (rows) => {
              let ok = 0;
              const targets = rows.filter(deletable);
              for (const v of targets) {
                try {
                  await adminApi.delete(`/icd/versions/${encodeURIComponent(v.id)}`);
                  ok += 1;
                } catch {
                  // counted below
                }
              }
              onDone();
              return { ok, failed: targets.length - ok };
            },
          },
        ]}
      />
      <div className="ops-actions">
        <Button variant="tertiary" loading={busy === "rollback"} disabled={busy !== null} onClick={rollback}>
          Önceki sürüme dön
        </Button>
      </div>
      <Message note={note} />
    </>
  );
}

const FILE_HINT: Record<IcdKind, string> = {
  icd10:
    "Hastane sisteminin kabul ettiği ICD-10 listesi (xlsx, csv ya da tsv; sütun adlarını başlık satırından yazın) ya da hastanenin ICD-10 dışa aktarımı / bölüm formları dosyasının ICD kataloğu (json; taraf ve bildirim işaretleri korunur, sütun eşlemesi gerekmez).",
  icd11:
    "WHO ICD-11 MMS dosyası (SimpleTabulation zip ya da xlsx) olduğu gibi yüklenir; sütun eşlemesi gerekmez. Başka bir listede kod, başlık ve WHO URI sütunlarını yazın. Bölüm formları dosyasının ICD kataloğu (json) da yüklenebilir.",
  map: "WHO eşleme dosyası (mapping.zip) olduğu gibi yüklenir; sütun eşlemesi gerekmez. Başka bir listede iki kod sütununu yazın. Bölüm formları dosyasındaki eşlemeler (json) denklik ve bölüm kapsamıyla alınır.",
};

function ImportCard({ page, onDone }: { page: IcdPage; onDone: () => void }) {
  const [kind, setKind] = useState<IcdKind>("icd10");
  const [busy, setBusy] = useState<"upload" | "fetch" | null>(null);
  const [note, setNote] = useState<Note | null>(null);
  const newest = page.versions[0]?.id ?? "";

  const done = (v: IcdVersion, what: IcdKind): Note => ({
    ok: true,
    text: `${v.id} oluşturuldu (etkin değil). ${importText(what, v)}${v.synthetic ? " Bu sürüm yalnızca deneme amaçlı işaretlendi." : ""} Kullanmak için sürümler tablosundan etkinleştirin.`,
  });

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const fields = new FormData(form);
    const columns: Record<string, string> = {};
    for (const name of page.columns[kind]) {
      const value = String(fields.get(`column:${name}`) ?? "").trim();
      fields.delete(`column:${name}`);
      if (value) columns[name] = value;
    }
    if (Object.keys(columns).length) fields.set("columns", JSON.stringify(columns));
    const file = (form.elements.namedItem("file") as HTMLInputElement | null)?.files?.[0];
    if (!file || !file.size) return setNote({ ok: false, text: "Bir dosya seçin." });
    fields.set("file", file);
    if (file.size > page.limits.upload_bytes) {
      return setNote({ ok: false, text: `Dosya çok büyük (en çok ${fmtNumber(Math.floor(page.limits.upload_bytes / 1048576))} MB).` });
    }
    setBusy("upload");
    setNote(null);
    try {
      const v = await adminApi.upload<IcdVersion>(`/icd/${kind}`, fields);
      setNote(done(v, kind));
      form.reset();
      onDone();
    } catch (err) {
      setNote(failed(err));
    } finally {
      setBusy(null);
    }
  };

  const fetchMap = async (base: string) => {
    setBusy("fetch");
    setNote(null);
    try {
      const v = await adminApi.post<IcdVersion>("/icd/map/fetch", base ? { base } : {});
      setNote(done(v, "map"));
      onDone();
    } catch (err) {
      setNote(failed(err));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card as="section" aria-labelledby="ice-aktar" className="ops-card glass-thick" id="ice-aktar-kart">
      <CardHeader label={<span role="heading" aria-level={3} id="ice-aktar">Liste içe aktar</span>} icon="inbox" tone="accent" meta="Dosya denetlenir, dönüştürülür ve yeni bir sürüm olur; içeriği günlüğe yazılmaz" />
      <form className="ops-form" onSubmit={submit} autoComplete="off" aria-labelledby="ice-aktar">
        <label>
          Ne yüklenecek
          <select name="kind-choice" value={kind} onChange={(e) => setKind(e.currentTarget.value as IcdKind)}>
            {(Object.keys(KIND_LABEL) as IcdKind[]).map((k) => (
              <option key={k} value={k}>
                {KIND_LABEL[k]}
              </option>
            ))}
          </select>
        </label>
        <p className="ops-sub">{FILE_HINT[kind]}</p>
        <label>
          Dosya
          <input name="file" type="file" accept=".xlsx,.csv,.tsv,.txt,.zip,.json" required />
        </label>
        <fieldset className="ops-form">
          <legend className="ops-sub">Sütun eşlemesi (dosyadaki sütun adları)</legend>
          {page.columns[kind].map((name) => (
            <label key={`${kind}:${name}`}>
              {columnLabel(name)}
              <input name={`column:${name}`} type="text" maxLength={200} spellCheck={false} />
            </label>
          ))}
        </fieldset>
        {kind === "map" ? null : (
          <label>
            Sürüm adı (kayıtlarda görünür)
            <input name="edition" type="text" maxLength={120} required={kind === "icd10"} />
          </label>
        )}
        <label>
          Karakter kodlaması (csv ve tsv için)
          <select name="encoding" defaultValue={page.encodings[0]}>
            {page.encodings.map((name) => (
              <option key={name} value={name}>
                {encodingLabel(name)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Temel sürüm (diğer listeler buradan alınır)
          <select name="base" defaultValue={newest} key={newest}>
            {page.versions.map((v) => (
              <option key={v.id} value={v.id}>
                {versionName(v)}
                {v.state === "active" ? " (etkin)" : ""}
              </option>
            ))}
          </select>
        </label>
        <fieldset className="ops-form">
          <legend className="ops-sub">Kaynak beyanı (her sürümle birlikte saklanır; kişi adı yazmayın)</legend>
          <label>
            Yayıncı
            <input name="publisher" type="text" maxLength={200} required />
          </label>
          <label>
            Sürüm ya da yayın tarihi
            <input name="release" type="text" maxLength={400} required />
          </label>
          <label>
            Lisans ya da yazılı izin (metni ya da nerede kayıtlı olduğu)
            <input name="licence" type="text" maxLength={1000} required />
          </label>
          <label>
            Listeyi sağlayan birim
            <select name="supplied_by" defaultValue={page.supplier_roles[0]}>
              {page.supplier_roles.map((role) => (
                <option key={role} value={role}>
                  {supplierLabel(role)}
                </option>
              ))}
            </select>
          </label>
        </fieldset>
        <div className="ops-actions">
          <Button type="submit" variant="primary" loading={busy === "upload"} disabled={busy !== null}>
            Yükle ve denetle
          </Button>
          {kind === "map" ? (
            <Button
              variant="secondary"
              loading={busy === "fetch"}
              disabled={busy !== null}
              onClick={(e) => fetchMap(String(new FormData(e.currentTarget.form ?? undefined).get("base") ?? ""))}
            >
              WHO eşlemesini indir
            </Button>
          ) : null}
        </div>
        {kind === "map" ? (
          <p className="ops-sub">
            İndirme, WHO&apos;nun resmî adresinden yapılır ve dosyanın sha256 özeti incelenen dosyayla aynı değilse reddedilir (<code>{page.who.map_sha256.slice(0, 12)}…</code>). Sunucunun internete çıkışı yoksa dosyayı başka bir bilgisayarda indirip buradan yükleyin.
          </p>
        ) : null}
      </form>
      <Message note={note} />
    </Card>
  );
}
