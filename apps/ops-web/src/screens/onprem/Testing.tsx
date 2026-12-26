"use client";
/**
 * "Test ve kabul" (issue 396): the acceptance and drill runs `onvizitctl` stored (`GET /admin/v1/testing`):
 * when, which kind, the kit and the phase, passed or failed with each row; and the enrolled kiosks, of which
 * the operator marks the test devices (the simulations' own kiosk, a commissioning tablet;
 * `PUT /admin/v1/testing/devices/{id}`, audited). Names, codes and times only: never a number or a person.
 */
import { InlineError, PageHeader, Skeleton } from "@onvizit/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useState } from "react";
import { adminRequest, isAdminApiError } from "@/lib/adminApi";
import { SETTINGS_WRITERS } from "@/onprem/nav";
import { useAdminSession } from "@/onprem/session";
import { failText, useAdmin } from "./Connections";

type Row = { name: string; ok: boolean; code: string };
export type AcceptanceRun = { id: string; kind: "acceptance" | "drill"; kit: string; phase: string; passed: boolean; failed: number; rows: Row[]; started_at: string | null; finished_at: string };
export type TestDevice = { id: string; label: string; test: boolean; enrolled_at: string; last_seen_at: string | null; revoked: boolean };
type Doc = { runs: AcceptanceRun[]; devices: TestDevice[] };

const KIND_TR: Record<AcceptanceRun["kind"], string> = { acceptance: "Kabul denetimi", drill: "Kesinti tatbikatı" };
const PHASE_TR: Record<string, string> = { commissioning: "kurulum", production: "canlı", "": "—" };

export function TestingScreen() {
  const { can } = useAdminSession();
  const editor = can(...SETTINGS_WRITERS);
  const [load, reload] = useAdmin<Doc>("/testing");
  const [open, setOpen] = useState<string | null>(null);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const mark = async (d: TestDevice, test: boolean) => {
    setNote(null);
    try {
      await adminRequest("PUT", `/testing/devices/${encodeURIComponent(d.id)}`, { body: { test } });
      setNote({ ok: true, text: test ? `${d.label} test cihazı olarak işaretlendi.` : `${d.label} artık gerçek kiosk.` });
      reload();
    } catch (e) {
      if (isAdminApiError(e) && e.status === 401) return;
      setNote({ ok: false, text: failText(e) });
    }
  };
  return (
    <>
      <PageHeader className="ops-header" module="ops" title="Test ve kabul" subtitle="Kabul denetimleri, kesinti tatbikatları ve test cihazları · her kayıt onvizitctl'den gelir" />
      <div className="onp-page onp-page--wide onp-testing">
        {load.status === "loading" ? <Skeleton variant="card" label="Yükleniyor" /> : null}
        {load.status === "error" ? <InlineError reason={load.text} onRetry={reload} /> : null}
        {load.status === "ready" ? (
          <>
            <section className="ops-card onp-testing__card" aria-labelledby="kabul-h">
              <h2 className="ops-cardhead__title" id="kabul-h">
                Çalıştırmalar
              </h2>
              {load.data.runs.length === 0 ? (
                <p className="ops-muted">Henüz kayıt yok. Sunucuda onvizitctl acceptance ya da onvizitctl drill çalıştırıldığında burada görünür.</p>
              ) : (
                <div className="ops-table-scroll" role="region" aria-label="Çalıştırmalar tablosu" tabIndex={0}>
                  <table className="ops-table">
                    <caption className="ov-sr-only">Kabul denetimleri ve kesinti tatbikatları, yeniden eskiye</caption>
                    <thead>
                      <tr>
                        <th scope="col">Bitiş</th>
                        <th scope="col">Tür</th>
                        <th scope="col">Kit</th>
                        <th scope="col">Aşama</th>
                        <th scope="col">Sonuç</th>
                        <th scope="col">
                          <span className="ov-sr-only">Satırlar</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {load.data.runs.map((r) => (
                        <RunRow key={r.id} run={r} open={open === r.id} onToggle={() => setOpen(open === r.id ? null : r.id)} />
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
            <section className="ops-card onp-testing__card" aria-labelledby="cihaz-h">
              <h2 className="ops-cardhead__title" id="cihaz-h">
                Test cihazları
              </h2>
              <p className="ops-muted">Test olarak işaretlenen kiosk (simülasyonların kendi kioskü, kurulum tableti) gerçek kiosklardan ayrı gösterilir.</p>
              {note ? (
                <p className={note.ok ? "onp-ok" : "onp-alert"} role={note.ok ? "status" : "alert"}>
                  {note.text}
                </p>
              ) : null}
              {load.data.devices.length === 0 ? (
                <p className="ops-muted">Kayıtlı kiosk yok (cihaz anahtarı kullanılmıyor).</p>
              ) : (
                <div className="ops-table-scroll" role="region" aria-label="Kiosklar tablosu" tabIndex={0}>
                  <table className="ops-table">
                    <caption className="ov-sr-only">Kayıtlı kiosklar</caption>
                    <thead>
                      <tr>
                        <th scope="col">Kiosk</th>
                        <th scope="col">Durum</th>
                        <th scope="col">Kayıt</th>
                        <th scope="col">Son görülme</th>
                        {editor ? <th scope="col">İşlem</th> : null}
                      </tr>
                    </thead>
                    <tbody>
                      {load.data.devices.map((d) => (
                        <tr key={d.id}>
                          <th scope="row">{d.label}</th>
                          <td>
                            <span className={d.revoked ? "ops-st ops-st--off" : d.test ? "ops-st ops-st--warn" : "ops-st"}>{d.revoked ? "İptal edildi" : d.test ? "Test cihazı" : "Gerçek kiosk"}</span>
                          </td>
                          <td className="ops-mono">{fmtDateTime(d.enrolled_at)}</td>
                          <td className="ops-mono">{d.last_seen_at ? fmtDateTime(d.last_seen_at) : "—"}</td>
                          {editor ? (
                            <td>
                              <button type="button" className="ops-btn ops-btn--secondary ops-btn--sm" onClick={() => void mark(d, !d.test)} aria-label={`${d.test ? "Test işaretini kaldır" : "Test cihazı yap"}: ${d.label}`}>
                                {d.test ? "Test işaretini kaldır" : "Test cihazı yap"}
                              </button>
                            </td>
                          ) : null}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        ) : null}
      </div>
    </>
  );
}

function RunRow({ run, open, onToggle }: { run: AcceptanceRun; open: boolean; onToggle: () => void }) {
  const label = `${KIND_TR[run.kind]} ${fmtDateTime(run.finished_at)}`;
  return (
    <>
      <tr>
        <td className="ops-mono">{fmtDateTime(run.finished_at)}</td>
        <td>{KIND_TR[run.kind]}</td>
        <td className="ops-mono">{run.kit || "—"}</td>
        <td>{PHASE_TR[run.phase] ?? run.phase}</td>
        <td>
          <span className={run.passed ? "ops-st" : "ops-st ops-st--bad"}>{run.passed ? "Geçti" : `Geçmedi · ${fmtNumber(run.failed)}/${fmtNumber(run.rows.length)} satır`}</span>
        </td>
        <td>
          <button type="button" className="ops-linkbtn" aria-expanded={open} onClick={onToggle} aria-label={open ? `Gizle: ${label} satırları` : `${fmtNumber(run.rows.length)} satır: ${label}`}>
            {open ? "Gizle" : `${fmtNumber(run.rows.length)} satır`}
          </button>
        </td>
      </tr>
      {open ? (
        <tr className="onp-testing__rows">
          <td colSpan={6}>
            <ul aria-label={`Satırlar: ${label}`}>
              {run.rows.map((r, i) => (
                <li key={`${r.name}-${i}`}>
                  <span className={r.ok ? "ops-st" : "ops-st ops-st--bad"}>{r.ok ? "Geçti" : "Geçmedi"}</span> <span className="ops-mono">{r.name}</span> <span className="ops-muted">{r.code}</span>
                </li>
              ))}
            </ul>
          </td>
        </tr>
      ) : null}
    </>
  );
}
