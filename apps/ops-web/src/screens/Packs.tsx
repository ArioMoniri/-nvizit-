"use client";
import { Card, CardHeader, KpiCard, Skeleton, StatusBadge, type Status } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useState, type FormEvent } from "react";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { departmentLabel, pipelineLabel } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { packsSentence } from "@/lib/sentence";
import type { Pack, PackDiff, PendingAction } from "@/lib/types";
import { sendOps, useOps, type OpsError } from "@/lib/useOps";

const STAGE_BADGE: Record<string, { status: Status; label: string }> = {
  done: { status: "ok", label: "Tamam" },
  running: { status: "waiting", label: "Sürüyor" },
  waiting: { status: "neutral", label: "Bekliyor" },
  failed: { status: "alarm", label: "Başarısız" },
};
const CANARY_STEPS = [10, 25, 50, 100];
const KIND_TR = { added: "Eklendi", removed: "Çıkarıldı", changed: "Değişti" } as const;

export function PacksScreen() {
  const packs = useOps<Pack[]>("packs");
  const pending = useOps<PendingAction[]>("actions/pending");
  const list = packs.status === "ready" ? packs.data.data : [];
  const candidates = list.filter((p) => p.state !== "active");
  const [selected, setSelected] = useState<string | null>(null);
  const current = selected ?? candidates[0]?.pack_id ?? null;
  const diff = useOps<PackDiff>(current ? `packs/${encodeURIComponent(current)}/diff` : null);
  const [canary, setCanary] = useState(CANARY_STEPS[0] ?? 10);
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const packActions = pending.status === "ready" ? pending.data.data.filter((a) => a.kind.startsWith("pack.")) : [];
  const active = list.filter((p) => p.state === "active");

  const promote = async (e: FormEvent) => {
    e.preventDefault();
    if (!current) return;
    setSending(true);
    setResult(null);
    try {
      await sendOps("POST", `packs/${encodeURIComponent(current)}/promote`, { canary_percent: canary });
      setResult({ ok: true, text: "Onay isteği oluşturuldu. Başka bir kişi, farklı bir güvenlik anahtarıyla 15 dakika içinde onaylamalı." });
      pending.reload();
    } catch (err) {
      setResult({ ok: false, text: (err as OpsError).message ?? "İstek gönderilemedi." });
    } finally {
      setSending(false);
    }
  };

  return (
    <Screen
      title="İçerik sürümleri"
      meta={metaLine(packs.status === "ready" ? packs.data.updated_at : null, "Tüm bölümler", packs.status === "ready" ? `${fmtNumber(list.length)} paket` : null)}
      primary={
        <a className="ops-btn ops-btn--primary ops-btn--md" href="#terfi">
          <span className="ops-btn__label">Terfi iste</span>
        </a>
      }
      source={packs.status === "ready" ? packs.data : null}
      focal={
        packs.status === "error"
          ? { state: "error", error: <OpsErrorBox error={packs.error} onRetry={packs.reload} /> }
          : packs.status === "ready"
            ? {
                state: "ready",
                label: "İçerik sürümleri",
                icon: "archive",
                sentence: packsSentence(list),
                kpis: [
                  { label: "Etkin", value: fmtNumber(active.length), context: "paket" },
                  { label: "Kanaryada", value: fmtNumber(list.filter((p) => p.state === "canary").length), context: "paket" },
                  { label: "Bekleyen onay", value: pending.status === "ready" ? fmtNumber(packActions.length) : "—", context: "dört göz" },
                ],
                chart: (
                  <table className="ops-table">
                    <caption>Bölümlere göre etkin paket</caption>
                    <thead>
                      <tr>
                        <th scope="col">Bölüm</th>
                        <th scope="col">Sürüm</th>
                        <th scope="col">Karma</th>
                        <th scope="col">İmzalayan</th>
                        <th scope="col" className="num">Kanarya</th>
                      </tr>
                    </thead>
                    <tbody>
                      {list.length ? (
                        list.map((p) => (
                          <tr key={p.pack_id}>
                            <th scope="row">{departmentLabel(p.department)}</th>
                            <td>
                              {p.version} <StatusBadge status={p.state === "active" ? "ok" : "waiting"} label={p.state === "active" ? "Etkin" : "Kanarya"} size="sm" />
                            </td>
                            <td>
                              <code>{p.hash}</code>
                            </td>
                            <td>
                              <code>{p.signer}</code>
                            </td>
                            <td className="num">%{fmtNumber(p.canary_percent)}</td>
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td colSpan={5}>Kayıtlı paket yok.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                ),
              }
            : { state: "loading" }
      }
      side={
        <KpiCard className="glass"
          label="Bekleyen dört göz"
          value={pending.status === "ready" ? fmtNumber(packActions.length) : "—"}
          context="içerik terfisi"
          href="/erisim#bekleyen"
        />
      }
    >
      <DataCard title="Yayın hattı" meta="Yazım → ikinci inceleme → altın testler → imza → kanarya → etkin" state={packs} skeleton="row">
        {(ps) =>
          ps.length ? (
            <table className="ops-table">
              <caption className="ops-visually-hidden">Paketlerin yayın hattı aşamaları</caption>
              <thead>
                <tr>
                  <th scope="col">Paket</th>
                  <th scope="col">Aşamalar</th>
                </tr>
              </thead>
              <tbody>
                {ps.map((p) => (
                  <tr key={p.pack_id}>
                    <th scope="row">
                      <code>{p.pack_id}</code>
                    </th>
                    <td>
                      <ol className="ops-pipeline" aria-label={`${p.pack_id} yayın hattı`}>
                        {p.pipeline.map((s) => {
                          const b = STAGE_BADGE[s.status] ?? { status: "neutral" as Status, label: s.status };
                          return (
                            <li key={s.stage}>
                              <StatusBadge status={b.status} label={`${pipelineLabel(s.stage)}: ${b.label}`} size="sm" />
                            </li>
                          );
                        })}
                      </ol>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p>Yayın hattında paket yok.</p>
          )
        }
      </DataCard>
      <Card as="section" aria-labelledby="fark-title" className="ops-card glass-thick">
        <CardHeader title="Fark görüntüleyici" id="fark-title" meta="Etkin sürüme göre değişen soru metinleri" />
        {candidates.length ? (
          <div className="ops-form">
            <label>
              Paket
              <select value={current ?? ""} onChange={(e) => setSelected(e.target.value)}>
                {candidates.map((p) => (
                  <option key={p.pack_id} value={p.pack_id}>
                    {p.pack_id}
                  </option>
                ))}
              </select>
            </label>
          </div>
        ) : (
          <p>Etkin olmayan (karşılaştırılacak) paket yok.</p>
        )}
        {current ? (
          diff.status === "loading" ? (
            <Skeleton variant="row" label="Fark yükleniyor" />
          ) : diff.status === "error" ? (
            <OpsErrorBox error={diff.error} onRetry={diff.reload} />
          ) : diff.data.data.changes?.length ? (
            <>
              <p className="ops-sub">
                {diff.data.data.from_version} → {diff.data.data.to_version}
              </p>
              <ul className="ops-diff">
                {diff.data.data.changes.map((c) => (
                  <li key={c.path}>
                    <div>
                      <StatusBadge status={c.kind === "removed" ? "alarm" : c.kind === "added" ? "ok" : "info"} label={KIND_TR[c.kind]} size="sm" />{" "}
                      <code>{c.path}</code>
                    </div>
                    {c.before !== null ? (
                      <p>
                        <span className="ops-visually-hidden">Önce: </span>
                        <del>{c.before}</del>
                      </p>
                    ) : null}
                    {c.after !== null ? (
                      <p>
                        <span className="ops-visually-hidden">Sonra: </span>
                        <ins>{c.after}</ins>
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p>Bu pakette etkin sürüme göre değişiklik yok.</p>
          )
        ) : null}
      </Card>
      <Card as="section" aria-labelledby="terfi-title" className="ops-card glass-thick" id="terfi">
        <CardHeader title="Dört göz ile terfi" id="terfi-title" meta="İstek siz yaparsınız; onayı başka bir kişi verir" />
        {current ? (
          <form className="ops-form" onSubmit={promote}>
            <p>
              Paket: <code>{current}</code>
            </p>
            <label>
              Kanarya oranı
              <select value={canary} onChange={(e) => setCanary(Number(e.target.value))}>
                {CANARY_STEPS.map((c) => (
                  <option key={c} value={c}>
                    %{c}
                  </option>
                ))}
              </select>
            </label>
            <div className="ops-actions">
              <Button type="submit" variant="secondary" loading={sending}>
                Onay iste
              </Button>
            </div>
            {result ? (
              <p role="status" className={result.ok ? "ops-ok" : "ops-bad"}>
                {result.text}
              </p>
            ) : null}
          </form>
        ) : (
          <p>Terfi edilecek paket yok.</p>
        )}
        {packActions.length ? (
          <table className="ops-table">
            <caption>Bekleyen içerik onayları</caption>
            <thead>
              <tr>
                <th scope="col">İşlem</th>
                <th scope="col">İsteyen</th>
                <th scope="col">Son</th>
              </tr>
            </thead>
            <tbody>
              {packActions.map((a) => (
                <tr key={a.action_id}>
                  <th scope="row">{a.summary_tr ?? a.target}</th>
                  <td>{a.requested_by_name ?? a.requested_by}</td>
                  <td>{fmtDateTime(a.expires_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </Card>
    </Screen>
  );
}
