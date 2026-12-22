"use client";
import { InlineError, StatusBadge } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useState, type FormEvent } from "react";
import { DataCard } from "@/components/DataCard";
import { Screen } from "@/components/Screen";
import { metaLine } from "@/lib/meta";
import { secretsSentence } from "@/lib/sentence";
import type { ProviderKey, Secrets } from "@/lib/types";
import { sendOps, useOps, type OpsError } from "@/lib/useOps";

const PROVIDER_TR: Record<string, { label: string; use: string }> = {
  elevenlabs: { label: "ElevenLabs", use: "Seslendirme, ses tanıma ve kullanım bilgisi" },
  llm: { label: "LLM (çıkarım uç noktası)", use: "Yönetilen olmayan LLM hatlarının anahtarı" },
  lambda: { label: "GPU sağlayıcı (Lambda)", use: "GPU denetleyicisinin örnek açıp kapatması" },
  glitchtip: { label: "GlitchTip", use: "Hata izleme API belirteci" },
};
const providerLabel = (p: string) => PROVIDER_TR[p]?.label ?? p;

/** Provider keys: write-only. The panel shows set / not set, who and when, and a short fingerprint;
 * a new key goes to OpenBao through a four-eyes action and services re-read it without a redeploy. */
export function ApiSettingsScreen() {
  const secrets = useOps<Secrets>("secrets");
  const providers = secrets.status === "ready" ? secrets.data.data.providers : [];
  const [editing, setEditing] = useState<ProviderKey | null>(null);
  const [sending, setSending] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!editing) return;
    const form = e.currentTarget;
    const value = String(new FormData(form).get("value") ?? "").trim();
    form.reset();
    if (value.length < 8 || /\s/.test(value)) {
      setMessage({ ok: false, text: "Anahtar en az 8 karakter olmalı ve boşluk içermemeli." });
      return;
    }
    setSending(true);
    setMessage(null);
    try {
      await sendOps("PUT", `secrets/${editing.provider}`, { value });
      setMessage({
        ok: true,
        text: `${providerLabel(editing.provider)} anahtarı onaya gönderildi. Başka bir platform operatörü 15 dakika içinde onaylayınca OpenBao'ya yazılır; servisler yeniden dağıtım olmadan bir dakika içinde okur.`,
      });
      setEditing(null);
    } catch (err) {
      setMessage({ ok: false, text: (err as OpsError).message });
    } finally {
      setSending(false);
    }
  };

  return (
    <Screen
      title="API ayarları"
      meta={metaLine(secrets.status === "ready" ? secrets.data.updated_at : null, "Sağlayıcı anahtarları", providers.length ? `${fmtNumber(providers.length)} sağlayıcı` : null)}
      source={secrets.status === "ready" ? secrets.data : null}
      focal={
        secrets.status === "error"
          ? { state: "error", error: <InlineError reason={secrets.error.message} onRetry={secrets.reload} /> }
          : secrets.status === "ready"
            ? {
                state: "ready",
                label: "Anahtarlar",
                icon: "platform",
                sentence: secretsSentence(providers),
                kpis: [
                  { label: "Ayarlı", value: providers.length ? `${providers.filter((p) => p.set).length}/${providers.length}` : "—", context: "OpenBao" },
                  { label: "Değişiklik", value: "Dört göz", context: "farklı kişi, farklı güvenlik anahtarı" },
                ],
              }
            : { state: "loading" }
      }
    >
      <DataCard title="Sağlayıcı anahtarları" meta="Yalnızca yazılır; değer hiçbir yerde gösterilmez, günlüğe ve denetim kaydına yazılmaz" state={secrets} skeleton="row">
        {(d) =>
          d.providers.length ? (
            <div className="ops-table-scroll" role="region" aria-label="Sağlayıcı anahtarları tablosu" tabIndex={0}>
              <table className="ops-table">
                <caption className="ops-visually-hidden">Sağlayıcı anahtarları</caption>
                <thead>
                  <tr>
                    <th scope="col">Sağlayıcı</th>
                    <th scope="col">Durum</th>
                    <th scope="col">Parmak izi</th>
                    <th scope="col">Ayarlayan</th>
                    <th scope="col">Tarih</th>
                    <th scope="col">
                      <span className="ops-visually-hidden">İşlem</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {d.providers.map((p) => (
                    <tr key={p.provider}>
                      <th scope="row">
                        {providerLabel(p.provider)}
                        <div className="ops-sub">{PROVIDER_TR[p.provider]?.use ?? ""}</div>
                      </th>
                      <td>
                        {p.error ? (
                          <StatusBadge status="alarm" label="Okunamadı" size="sm" />
                        ) : (
                          <StatusBadge status={p.set ? "ok" : "neutral"} label={p.set ? "Ayarlı" : "Ayarlı değil"} size="sm" />
                        )}
                      </td>
                      <td>{p.fingerprint ? <code>{p.fingerprint}</code> : "—"}</td>
                      <td>{p.set_by ? (p.set_by.approved_by ? `${p.set_by.requested_by} · onay ${p.set_by.approved_by}` : p.set_by.requested_by) : "—"}</td>
                      <td>{p.updated_at ? fmtDateTime(p.updated_at) : "—"}</td>
                      <td>
                        <Button
                          variant="tertiary"
                          onClick={() => {
                            setMessage(null);
                            setEditing(p);
                          }}
                        >
                          {p.set ? "Değiştir" : "Ayarla"}
                          <span className="ops-visually-hidden">: {providerLabel(p.provider)} anahtarı</span>
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>OpenBao&apos;dan sağlayıcı durumu gelmedi; anahtar deposu bu ortamda bağlı olmayabilir.</p>
          )
        }
      </DataCard>
      {editing ? (
        <form className="ops-form ops-card glass-thick" onSubmit={submit} autoComplete="off" aria-label={`${providerLabel(editing.provider)} anahtarı`}>
          <p className="ops-sub">
            {providerLabel(editing.provider)}: yeni anahtar onaylanana kadar OpenBao&apos;da bekleme alanında tutulur, onaydan sonra etkin olur. Panel yalnızca parmak izini gösterir.
          </p>
          <label>
            Yeni anahtar
            <input name="value" type="password" autoComplete="off" spellCheck={false} minLength={8} maxLength={4096} required />
          </label>
          <div className="ops-actions">
            <Button type="submit" variant="primary" loading={sending}>
              Onaya gönder
            </Button>
            <Button variant="tertiary" onClick={() => setEditing(null)}>
              Vazgeç
            </Button>
          </div>
        </form>
      ) : null}
      {message ? (
        <p role="status" className={message.ok ? "ops-ok" : "ops-bad"}>
          {message.text}
        </p>
      ) : null}
    </Screen>
  );
}
