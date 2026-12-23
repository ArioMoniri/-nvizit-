"use client";
import { CompareTable, KpiCard, StatusBadge, type Status } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDate, fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useState } from "react";
import { DataCard, OpsErrorBox } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { roleLabel } from "@/lib/labels";
import { metaLine } from "@/lib/meta";
import { accessSentence } from "@/lib/sentence";
import type { Access, Account, PendingAction } from "@/lib/types";
import { countdown, useNow } from "@/lib/useNow";
import { opsUrl, sendOps, useOps, type OpsError } from "@/lib/useOps";
import { ShortId } from "@/components/ShortId";
import { DataTable } from "@/components/data";

const DAY = 86_400_000;

export function inactivity(a: Account, now: Date): { status: Status; label: string } {
  if (a.disabled) return { status: "archive", label: "Kapatıldı" };
  if (!a.inactivity_disable_at) return { status: "neutral", label: "Bilinmiyor" };
  const left = new Date(a.inactivity_disable_at).getTime() - now.getTime();
  if (left <= 0) return { status: "alarm", label: "Sınır geçti" };
  const days = Math.ceil(left / DAY);
  return days <= 7 ? { status: "waiting", label: `${days} gün kaldı` } : { status: "ok", label: `${days} gün kaldı` };
}

export function AccessScreen() {
  const access = useOps<Access>("access");
  const pending = useOps<PendingAction[]>("actions/pending");
  const now = useNow(1000);
  const d = access.status === "ready" ? access.data.data : null;
  const actions = pending.status === "ready" ? pending.data.data : [];
  const accounts = d ? d.realms.flatMap((r) => r.accounts) : [];

  return (
    <Screen
      title="Erişim"
      meta={metaLine(access.status === "ready" ? access.data.updated_at : null, "Tüm alanlar", d ? `${fmtNumber(accounts.length)} hesap` : null)}
      primary={
        <a className="ops-btn ops-btn--primary ops-btn--md" href={opsUrl("access/review.csv")} download>
          <span className="ops-btn__label">Gözden geçirme CSV</span>
        </a>
      }
      source={access.status === "ready" ? access.data : null}
      focal={
        access.status === "error"
          ? { state: "error", error: <OpsErrorBox error={access.error} onRetry={access.reload} /> }
          : d
            ? {
                state: "ready",
                label: "Hesaplar",
                icon: "platform",
                sentence: accessSentence(d, actions, now),
                kpis: [
                  { label: "Etkin hesap", value: fmtNumber(accounts.filter((a) => !a.disabled).length), context: "tüm alanlar" },
                  { label: "Kapatılmış", value: fmtNumber(accounts.filter((a) => a.disabled).length), context: "hareketsizlik veya el ile" },
                  { label: "Sınır", value: d.inactivity_days === null ? "—" : `${d.inactivity_days} gün`, context: "hareketsizlikte otomatik kapanma" },
                ],
                chart: (
                  <CompareTable
                    caption="Alanlara göre hesap sayısı"
                    meaning="neutral"
                    columns={{ label: "Alan", value: "Hesap", delta: "Değişim" }}
                    rows={d.realms.map((r) => ({ id: r.realm, label: r.realm, value: r.accounts.length, display: fmtNumber(r.accounts.length) }))}
                  />
                ),
              }
            : { state: "loading" }
      }
      side={<KpiCard className="glass" label="Bekleyen onay" value={pending.status === "ready" ? fmtNumber(actions.length) : "—"} context="dört göz" href="#bekleyen" />}
    >
      <DataCard id="bekleyen" title="Bekleyen dört göz onayları" meta="Farklı kişi ve farklı güvenlik anahtarı · 15 dakika" state={pending} skeleton="row">
        {(list) => <PendingTable actions={list} now={now} onDone={pending.reload} />}
      </DataCard>
      <DataCard title="Hesaplar ve roller" meta="60 günlük hareketsizlikte otomatik kapanır" state={access} skeleton="row">
        {(a) =>
          a.realms.length ? (
            // The quarterly review CSV above is the audited export; the table offers none of its own.
            <DataTable
              id="erisim-hesaplar"
              title="Hesaplar ve roller"
              rows={a.realms.flatMap((r) => r.accounts.map((acc) => ({ realm: r.realm, acc })))}
              rowKey={(x) => `${x.realm}:${x.acc.account_id}`}
              noun="accounts"
              csv={false}
              columns={[
                { id: "account", header: "Hesap", value: (x) => x.acc.username ?? x.acc.account_id, sub: (x) => <code>{x.acc.account_id}</code> },
                { id: "realm", header: "Alan", value: (x) => x.realm, filter: "select", cell: (x) => <code>{x.realm}</code> },
                { id: "roles", header: "Roller", value: (x) => x.acc.roles.map(roleLabel).join(", ") || "—", filter: "text" },
                { id: "login", header: "Son giriş", value: (x) => (x.acc.last_login_at ? fmtDate(x.acc.last_login_at) : "—"), sortValue: (x) => x.acc.last_login_at ?? "", nowrap: true },
                {
                  id: "inactive",
                  header: "Hareketsizlik",
                  value: (x) => inactivity(x.acc, now).label,
                  sortValue: (x) => x.acc.inactivity_disable_at ?? "",
                  filter: "select",
                  cell: (x) => {
                    const st = inactivity(x.acc, now);
                    return <StatusBadge status={st.status} label={st.label} size="sm" />;
                  },
                },
              ]}
            />
          ) : (
            <p>Hesap listesi boş.</p>
          )
        }
      </DataCard>
    </Screen>
  );
}

function PendingTable({ actions, now, onDone }: { actions: PendingAction[]; now: Date; onDone: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  if (!actions.length) return <p>Bekleyen dört göz onayı yok.</p>;

  const approve = async (id: string) => {
    setBusy(id);
    setMessage(null);
    try {
      await sendOps("POST", `actions/${encodeURIComponent(id)}/approve`);
      setMessage({ ok: true, text: "Onaylandı." });
      onDone();
    } catch (e) {
      setMessage({ ok: false, text: (e as OpsError).message });
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <p className="ops-sub">Onay, isteyen kişiden farklı bir kişi tarafından ve farklı bir güvenlik anahtarıyla verilmelidir.</p>
      <table className="ops-table">
        <caption className="ops-visually-hidden">Bekleyen işlemler</caption>
        <thead>
          <tr>
            <th scope="col">İşlem</th>
            <th scope="col">İsteyen</th>
            <th scope="col">İstek</th>
            <th scope="col">Kalan süre</th>
            <th scope="col">
              <span className="ops-visually-hidden">Onay</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {actions.map((a) => {
            const c = countdown(a.expires_at, now);
            return (
              <tr key={a.action_id}>
                <th scope="row">
                  {a.summary_tr ?? a.target}
                  <div className="ops-sub">
                    <code>{a.kind}</code> · <ShortId id={a.action_id} />
                  </div>
                </th>
                <td>{a.requested_by_name ?? a.requested_by}</td>
                <td>{fmtDateTime(a.requested_at)}</td>
                <td className="ops-countdown">
                  <StatusBadge status={c.expired ? "archive" : "waiting"} label={c.expired ? "Süre doldu" : c.text} size="sm" />
                </td>
                <td>
                  <Button variant="secondary" disabled={c.expired || busy !== null} loading={busy === a.action_id} onClick={() => approve(a.action_id)}>
                    Onayla
                  </Button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {message ? (
        <p role="status" className={message.ok ? "ops-ok" : "ops-bad"}>
          {message.text}
        </p>
      ) : null}
    </>
  );
}
