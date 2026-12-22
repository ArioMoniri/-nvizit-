"use client";
import { Card, CardHeader, EmptyState, InlineError, Skeleton, StatusBadge } from "@onvizit/ui";
import { Button } from "@/components/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useMemo, useState } from "react";
import { ShortId } from "@/components/ShortId";
import { can, conditionTr } from "@/lib/catalogue";
import { roleLabel } from "@/lib/labels";
import { CHANGE_TR, EMPTY_CHANGES, problemTr, toggled, type Changes, type DiffLine, type Structure, type Tree } from "@/lib/questionAdmin";
import type { Load } from "@/lib/useCatalogue";
import { SignStep } from "./SignStep";

type Props = {
  structure: Load<Structure>;
  tree: Load<Tree>;
  roles: string[];
  busy: boolean;
  onSave: (changes: Changes) => Promise<void>;
  onDiscard: () => Promise<void>;
  onSign: (revisionSha256: string) => Promise<void>;
  onRollback: () => Promise<void>;
  onRetry: () => void;
};

/** Değişiklikler: a department's structure revision. Questions and follow-ups are switched off in a draft;
 * the protocol checks run on it; a clinical approver signs exactly the change set shown, or rolls back to the
 * previous signed revision. */
export function ChangesView({ structure, tree, roles, busy, onSave, onDiscard, onSign, onRollback, onRetry }: Props) {
  if (structure.status === "loading" || tree.status === "loading") return <Skeleton variant="card" label="Değişiklikler yükleniyor" />;
  if (structure.status === "error") return <InlineError reason={structure.message} onRetry={onRetry} />;
  if (tree.status === "error") return <InlineError reason={tree.message} onRetry={onRetry} />;
  const key = `${structure.data.draft?.revision_sha256 ?? ""}:${structure.data.active?.approved_sha256 ?? ""}`;
  return <Loaded key={key} s={structure.data} t={tree.data} roles={roles} busy={busy} onSave={onSave} onDiscard={onDiscard} onSign={onSign} onRollback={onRollback} />;
}

type LoadedProps = Omit<Props, "structure" | "tree" | "onRetry"> & { s: Structure; t: Tree };

function Loaded({ s, t, roles, busy, onSave, onDiscard, onSign, onRollback }: LoadedProps) {
  const start = s.draft?.changes ?? s.active?.changes ?? EMPTY_CHANGES;
  const [changes, setChanges] = useState<Changes>(start);
  const [filter, setFilter] = useState("");
  const [signing, setSigning] = useState(false);
  const [rolling, setRolling] = useState(false);
  const editor = can.edit(roles);
  const approver = can.approve(roles);
  const dirty = JSON.stringify(changes) !== JSON.stringify(start);
  const needle = filter.trim().toLocaleLowerCase("tr");
  const switchable = useMemo(
    () => t.items.filter((i) => !i.lock && (!needle || `${i.label} ${i.item_id} ${i.text}`.toLocaleLowerCase("tr").includes(needle))),
    [t.items, needle],
  );
  const followups = t.triggers.filter((x) => !x.lock);
  const labels = new Map(t.items.map((i) => [i.item_id, i.label]));
  const draft = s.draft;
  const active = s.active;
  return (
    <div className="qa-tree">
      <Card as="section" aria-label="Yürürlükteki revizyon" className="ops-card glass-thick qa-group">
        <CardHeader label="Yürürlükteki revizyon" icon="check" tone="neutral" />
        {active ? (
          <>
            <dl className="ops-kv">
              <dt>Durum</dt>
              <dd>
                {active.empty
                  ? "İmzalı paket (panel revizyonu yok)"
                  : `${fmtNumber(active.changes.deactivate_items.length)} soru, ${fmtNumber(active.changes.deactivate_triggers.length)} kural kapalı, ${fmtNumber(Object.keys(active.changes.trigger_edits).length)} kural değişik`}
              </dd>
              <dt>{active.action === "sign" ? "İmzalayan" : "Geri alan"}</dt>
              <dd>
                {roleLabel(active.signer_role)} · {fmtDateTime(active.decided_at)}
              </dd>
              <dt>Özet (approved_sha256)</dt>
              <dd>
                <ShortId id={active.approved_sha256} />
              </dd>
              <dt>Paket özeti</dt>
              <dd>
                <ShortId id={s.pack_hash} />
              </dd>
            </dl>
            {!s.active_applies ? (
              <p role="alert" className="ops-note ops-note--warn">
                {problemTr("signed_revision_not_applied")}
              </p>
            ) : null}
          </>
        ) : (
          <p className="ops-sub">Bu bölüm imzalı paketle çalışıyor; panelden imzalanmış bir yapı değişikliği yok.</p>
        )}
        {approver && s.can_rollback ? (
          rolling ? (
            <div className="ops-confirm" role="group" aria-label="Geri alma onayı">
              <p className="ops-confirm__title">Önceki imzalı revizyona dönülsün mü?</p>
              <p className="ops-sub">Bölüm, bu revizyondan önce imzalanmış yapıyla (yoksa imzalı paketle) çalışır. Kayıt silinmez; geri alma da imzanızla kaydedilir.</p>
              <div className="ops-actions">
                <Button
                  variant="danger"
                  disabled={busy}
                  onClick={() => {
                    setRolling(false);
                    void onRollback();
                  }}
                >
                  Geri al
                </Button>
                <Button variant="tertiary" onClick={() => setRolling(false)}>
                  Vazgeç
                </Button>
              </div>
            </div>
          ) : (
            <div className="ops-actions">
              <Button variant="secondary" disabled={busy} onClick={() => setRolling(true)}>
                Önceki imzalı revizyona dön
              </Button>
            </div>
          )
        ) : null}
      </Card>

      <Card as="section" aria-label="Taslak" className="ops-card glass-thick qa-group">
        <CardHeader label="Taslak" icon="clock" tone="neutral" meta={draft ? `${roleLabel(draft.author_role)} · ${fmtDateTime(draft.updated_at)}` : undefined} />
        {draft ? (
          <>
            <p className="ops-sub">
              Taslak hastaya ulaşmaz. Özet <ShortId id={draft.revision_sha256} />
            </p>
            <DiffList diff={draft.diff} labels={labels} />
            {draft.problems.length ? (
              <div role="alert" className="qa-sign__problems">
                <p>Protokol denetimleri geçmedi:</p>
                <ul>
                  {draft.problems.map((p) => (
                    <li key={p}>{problemTr(p)}</li>
                  ))}
                </ul>
              </div>
            ) : (
              <p className="ops-sub">
                <StatusBadge status="ok" label="Protokol denetimleri geçti" size="sm" /> Kilitler, derleme ve P10 (her kırmızı bayrak sorulabilir).
              </p>
            )}
            <div className="ops-actions">
              {approver ? (
                <Button variant="primary" disabled={busy || !draft.signable || signing || dirty} onClick={() => setSigning(true)}>
                  İmzaya geç
                </Button>
              ) : null}
              {editor || approver ? (
                <Button variant="danger" disabled={busy} onClick={() => void onDiscard()}>
                  Taslağı sil
                </Button>
              ) : null}
            </div>
            {signing ? (
              <SignStep
                title={`İmza adımı: ${t.department.name} yapı revizyonu`}
                role={roleLabel("clinical_approver")}
                sha256={draft.revision_sha256}
                problems={draft.problems.map(problemTr)}
                busy={busy}
                facts={[
                  { label: "Taslağı yazan", value: roleLabel(draft.author_role) },
                  { label: "İmzalı paket özeti", value: <code>{draft.base_pack_hash}</code> },
                ]}
                onCancel={() => setSigning(false)}
                onSign={() => {
                  setSigning(false);
                  void onSign(draft.revision_sha256);
                }}
              >
                <DiffList diff={draft.diff} labels={labels} />
              </SignStep>
            ) : null}
          </>
        ) : (
          <p className="ops-sub">Taslak yok. Aşağıdan soru ya da ek soru kuralı kapatıp taslak kaydedin.</p>
        )}
      </Card>

      {editor ? (
        <Card as="section" aria-label="Yapıyı düzenle" className="ops-card glass-thick qa-group">
          <CardHeader label="Yapıyı düzenle" icon="inbox" tone="neutral" meta={`${fmtNumber(changes.deactivate_items.length)} soru · ${fmtNumber(changes.deactivate_triggers.length)} kural kapalı`} />
          <p className="ops-sub">Kırmızı bayraklar, kuralların okuduğu sorular, temel sorular ve kırmızı bayrak sorusu açan kurallar burada yoktur: panelden kapatılamaz ve değiştirilemez.</p>
          <div className="ops-form qa-filter">
            <label>
              Soru süz
              <input type="search" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Etiket, metin ya da kimlik" />
            </label>
          </div>
          <fieldset className="qa-switches">
            <legend>Sorular (işaretli olan sorulur)</legend>
            {switchable.map((i) => (
              <label key={i.item_id} className="qa-check">
                <input type="checkbox" checked={!changes.deactivate_items.includes(i.item_id)} onChange={() => setChanges((c) => toggled(c, "deactivate_items", i.item_id))} />
                <span>
                  {i.label} <span className="ops-sub">· {i.text}</span>
                </span>
              </label>
            ))}
          </fieldset>
          <fieldset className="qa-switches">
            <legend>Ek soru kuralları (işaretli olan açar)</legend>
            {followups.map((x) => (
              <label key={x.trigger_id} className="qa-check">
                <input type="checkbox" checked={!changes.deactivate_triggers.includes(x.trigger_id)} onChange={() => setChanges((c) => toggled(c, "deactivate_triggers", x.trigger_id))} />
                <span>
                  <code>{x.trigger_id}</code>{" "}
                  <span className="ops-sub">
                    · {conditionTr(x.when)} → {x.opens.map((id) => labels.get(id) ?? id).join(", ") || "—"}
                  </span>
                </span>
              </label>
            ))}
          </fieldset>
          <div className="ops-actions">
            <Button variant="primary" disabled={busy || !dirty} onClick={() => void onSave(changes)}>
              Taslağı kaydet
            </Button>
            <Button variant="tertiary" disabled={busy || !dirty} onClick={() => setChanges(start)}>
              Seçimi geri al
            </Button>
          </div>
        </Card>
      ) : null}

      {s.history.length ? (
        <Card as="section" aria-label="Geçmiş" className="ops-card glass-thick qa-group">
          <CardHeader label="Geçmiş" icon="archive" tone="neutral" />
          <ul className="qa-rules">
            {s.history.map((h) => (
              <li key={h.id} className="qa-rule">
                <div className="qa-rule__head">
                  <StatusBadge status={h.action === "sign" ? "ok" : "info"} label={h.action === "sign" ? "İmzalandı" : "Geri alındı"} size="sm" />
                  <span>
                    {roleLabel(h.signer_role)} · {fmtDateTime(h.decided_at)}
                  </span>
                  <ShortId id={h.approved_sha256} />
                </div>
              </li>
            ))}
          </ul>
        </Card>
      ) : (
        <EmptyState compact title="Henüz imzalı yapı değişikliği yok" description="İmzalanan ve geri alınan her revizyon burada listelenir." />
      )}
    </div>
  );
}

function DiffList({ diff, labels }: { diff: DiffLine[]; labels: Map<string, string> }) {
  if (!diff.length) return <p className="ops-sub">Yürürlükteki revizyona göre fark yok.</p>;
  return (
    <ul className="ops-diff" aria-label="Fark">
      {diff.map((d) => (
        <li key={`${d.change}:${d.id}`}>
          <strong>{CHANGE_TR[d.change]}:</strong> {d.change.startsWith("item") ? (labels.get(d.id) ?? d.label) : <code>{d.id}</code>}
          {d.change.endsWith("_off") ? (
            <>
              {" "}
              <del>açık</del> → <ins>kapalı</ins>
            </>
          ) : d.change.endsWith("_on") ? (
            <>
              {" "}
              <del>kapalı</del> → <ins>açık</ins>
            </>
          ) : null}
        </li>
      ))}
    </ul>
  );
}
