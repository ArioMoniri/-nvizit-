"use client";
import { Card, CardHeader, EmptyState, InlineError, SegmentedControl, Skeleton, StatusBadge, type Status } from "@onvizit/ui";
import { Button, ButtonLink } from "@/components/ui";
import { fmtDateTime, fmtNumber } from "@onvizit/ui/format";
import { useState } from "react";
import { ShortId } from "@/components/ShortId";
import { LANGUAGE_TR, conditionTr, fieldTr } from "@/lib/catalogue";
import { roleLabel } from "@/lib/labels";
import { CLIP_TR, SIGNED_TR, TRIGGER_STATE_TR, lockTr, type ClipState, type Tree, type TreeItem, type TreeLine, type TreeTrigger } from "@/lib/questionAdmin";
import type { Load } from "@/lib/useCatalogue";

type Show = "all" | "red" | "outdated" | "off";
const SHOW = [
  { value: "all" as const, label: "Tümü" },
  { value: "red" as const, label: "Kırmızı bayrak" },
  { value: "outdated" as const, label: "Klip güncel değil" },
  { value: "off" as const, label: "Kapatılan" },
];
export const CLIP_STATUS: Record<ClipState, Status> = { current: "ok", outdated: "waiting", missing: "neutral" };

const shown = (item: TreeItem, show: Show) =>
  item.match &&
  (show === "all" || (show === "red" && item.red_flag) || (show === "outdated" && item.lines.some((l) => l.clip.state === "outdated")) || (show === "off" && item.deactivated));

type Props = {
  tree: Load<Tree>;
  search: string;
  language: string;
  languages: string[];
  onSearch: (q: string) => void;
  onLanguage: (lang: string) => void;
  onRetry: () => void;
  /** Opens the wording editor of the question catalogue (Sorular) for an item of a department. */
  wordingHref: (department: string, itemId: string) => string;
};

/** The question tree of one department: sections and modules as the patient meets them, the follow-up rules
 * that open each question, the red flags, the decision rules and RED scripts, and per line its signed status,
 * hash and clip status. Read-only: a change is a draft (wording: Sorular; structure: Değişiklikler). */
export function TreeView({ tree, search, language, languages, onSearch, onLanguage, onRetry, wordingHref }: Props) {
  const [typed, setTyped] = useState(search);
  const [show, setShow] = useState<Show>("all");
  if (tree.status === "loading") return <Skeleton variant="card" label="Soru ağacı yükleniyor" />;
  if (tree.status === "error") return <InlineError reason={tree.message} onRetry={onRetry} />;
  const t = tree.data;
  const triggers = new Map(t.triggers.map((x) => [x.trigger_id, x]));
  const labels = new Map(t.items.map((i) => [i.item_id, i.label]));
  const visible = t.items.filter((i) => shown(i, show));
  const editHref = (itemId: string) => wordingHref(t.department.code, itemId);
  const top = visible.filter((i) => !i.module);
  const inModule = (id: string) => visible.filter((i) => i.module === id);
  return (
    <div className="qa-tree">
      <Card as="section" aria-label="Paket" className="ops-card glass-thick qa-head">
        <div className="qa-head__title">
          <h2>{t.department.name}</h2>
          <StatusBadge status={t.department.signed_status === "signed" ? "ok" : "waiting"} label={SIGNED_TR[t.department.signed_status]} size="sm" />
          {t.department.revision_sha256 ? <StatusBadge status="info" label="İmzalı panel revizyonu" size="sm" /> : null}
        </div>
        <dl className="ops-kv qa-head__facts">
          <dt>İmzalı paket özeti</dt>
          <dd>
            <ShortId id={t.department.signed_pack_hash} />
          </dd>
          <dt>Kullanılan paket özeti</dt>
          <dd>
            <ShortId id={t.department.pack_hash} />
          </dd>
          {t.department.revision_sha256 ? (
            <>
              <dt>Revizyon özeti (approved_sha256)</dt>
              <dd>
                <ShortId id={t.department.revision_sha256} />
              </dd>
            </>
          ) : null}
          <dt>Soru</dt>
          <dd>
            {fmtNumber(t.counts.items)} · {fmtNumber(t.counts.red_flags)} kırmızı bayrak
            {t.counts.deactivated ? ` · ${fmtNumber(t.counts.deactivated)} kapalı` : ""}
            {t.counts.outdated_clips ? ` · ${fmtNumber(t.counts.outdated_clips)} klip güncel değil` : ""}
          </dd>
        </dl>
        <form
          className="ops-form qa-toolbar"
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            onSearch(typed.trim());
          }}
        >
          <label>
            Ağaçta ara
            <input type="search" value={typed} maxLength={120} onChange={(e) => setTyped(e.target.value)} placeholder="Soru metni, etiket ya da kimlik" />
          </label>
          <label>
            Dil
            <select value={language} onChange={(e) => onLanguage(e.target.value)}>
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
        <SegmentedControl<Show> label="Göster" options={SHOW} value={show} onChange={setShow} />
        {search ? (
          <p className="ops-sub" role="status">
            “{search}” için {fmtNumber(t.counts.matches)} soru bulundu.
          </p>
        ) : null}
      </Card>

      {!visible.length ? <EmptyState compact title="Bu süzgece uyan soru yok" description="Aramayı ya da süzgeci değiştirin." /> : null}

      {t.sections.map((s) => {
        const items = top.filter((i) => i.section === s.section_id);
        if (!items.length) return null;
        return (
          <Card key={s.section_id} as="section" aria-label={`Bölüm: ${s.title}`} className="ops-card glass-thick qa-group">
            <CardHeader label={s.title} icon="inbox" tone="neutral" meta={`${fmtNumber(items.length)} soru`} />
            <ul className="qa-items">
              {items.map((i) => (
                <ItemNode key={i.item_id} item={i} triggers={triggers} labels={labels} wordingHref={editHref} />
              ))}
            </ul>
          </Card>
        );
      })}

      {t.modules.map((m) => {
        const items = inModule(m.module_id);
        if (!items.length) return null;
        return (
          <Card key={m.module_id} as="section" aria-label={`Modül: ${m.title}`} className="ops-card glass-thick qa-group qa-group--module">
            <CardHeader label={m.title} icon="chevron-right" tone="neutral" meta={`${fmtNumber(items.length)} ek soru`} />
            <p className="ops-sub">
              {m.opened_by.length ? (
                <>
                  Açan kural: <FollowupNames ids={m.opened_by} triggers={triggers} />
                </>
              ) : (
                "Bu bölümde bu modülü açan bir kural yok; sorular yalnızca hikâyede anlatılırsa kaydedilir."
              )}
            </p>
            <ul className="qa-items">
              {items.map((i) => (
                <ItemNode key={i.item_id} item={i} triggers={triggers} labels={labels} wordingHref={editHref} />
              ))}
            </ul>
          </Card>
        );
      })}

      <FollowupRulesCard t={t} />
      <RedRulesCard t={t} />
    </div>
  );
}

function FollowupNames({ ids, triggers }: { ids: string[]; triggers: Map<string, TreeTrigger> }) {
  return (
    <>
      {ids.map((id, n) => (
        <span key={id}>
          {n ? ", " : ""}
          <code>{id}</code>
          {triggers.get(id)?.state === "off" ? " (kapalı)" : ""}
        </span>
      ))}
    </>
  );
}

function ItemNode({ item, triggers, labels, wordingHref }: { item: TreeItem; triggers: Map<string, TreeTrigger>; labels: Map<string, string>; wordingHref: (id: string) => string }) {
  const main = item.lines.find((l) => l.field === "text") ?? item.lines[0]!;
  const outdated = item.lines.filter((l) => l.clip.state === "outdated").length;
  const opens = item.reads.flatMap((id) => (triggers.get(id)?.opens ?? []).filter((x) => x !== item.item_id));
  return (
    <li className={item.deactivated ? "qa-item is-off" : item.red_flag ? "qa-item qa-item--red" : "qa-item"}>
      <details>
        <summary>
          <span className="qa-item__label">
            {item.red_flag ? (
              <span className="qa-flag" aria-hidden="true">
                !
              </span>
            ) : null}
            {item.label}
          </span>
          <span className="qa-item__text">{item.text}</span>
          <span className="qa-badges">
            {item.red_flag ? <StatusBadge status="alarm" label="Kırmızı bayrak" size="sm" /> : null}
            {item.deactivated ? <StatusBadge status="waiting" label="Kapalı (panel revizyonu)" size="sm" /> : null}
            {item.not_asked ? <StatusBadge status="neutral" label="Doktor tamamlar" size="sm" /> : null}
            {main.state === "overlay" && main.signoff ? <StatusBadge status="info" label="Onaylı değişiklik" size="sm" /> : null}
            {item.lines.some((l) => l.draft) ? <StatusBadge status="waiting" label="Taslak bekliyor" size="sm" /> : null}
            <StatusBadge status={CLIP_STATUS[main.clip.state]} label={outdated ? `${CLIP_TR.outdated} (${fmtNumber(outdated)})` : CLIP_TR[main.clip.state]} size="sm" />
          </span>
        </summary>
        <div className="qa-item__body">
          <p className="ops-sub">
            <code>{item.item_id}</code> · {item.kind} · {item.tier}
            {item.lock ? ` · ${lockTr(item.lock)}` : " · panelden kapatılabilir (imza ile)"}
          </p>
          {item.opened_by.length || opens.length ? (
            <div className="qa-graph" aria-label="Ek soru bağlantıları">
              {item.opened_by.length ? (
                <p className="ops-sub">
                  Bu soruyu açan: <FollowupNames ids={item.opened_by} triggers={triggers} />
                </p>
              ) : null}
              {opens.length ? <p className="ops-sub">Yanıtı açabilir: {[...new Set(opens)].map((id) => labels.get(id) ?? id).join(", ")}</p> : null}
            </div>
          ) : null}
          <ul className="qa-lines">
            {item.lines.map((l) => (
              <LineNode key={l.key} line={l} />
            ))}
          </ul>
          <ButtonLink variant="secondary" href={wordingHref(item.item_id)}>
            Metni düzenle (Sorular)
          </ButtonLink>
        </div>
      </details>
    </li>
  );
}

function LineNode({ line }: { line: TreeLine }) {
  return (
    <li className="qa-line">
      <div className="qa-line__head">
        <strong>{fieldTr({ field: line.field as never, part: line.part })}</strong>
        <StatusBadge status={CLIP_STATUS[line.clip.state]} label={CLIP_TR[line.clip.state]} size="sm" />
        {line.clip.live_tts ? <span className="ops-sub">canlı seslendirilir</span> : null}
      </div>
      <p className="qa-line__text">{line.text}</p>
      {line.state === "overlay" ? (
        <p className="ops-sub">
          İmzalı metin: <q>{line.signed_text}</q>
        </p>
      ) : null}
      <p className="ops-sub qa-hashes">
        Metin özeti <ShortId id={line.text_sha256} />
        {line.approved_sha256 ? (
          <>
            {" "}
            · onaylanan özet <ShortId id={line.approved_sha256} />
          </>
        ) : null}
        {line.signoff ? ` · ${line.signoff.action === "approve" ? "imzalayan" : "geri alan"}: ${roleLabel(line.signoff.role)}, ${fmtDateTime(line.signoff.at)}` : " · imzalı paket metni"}
      </p>
    </li>
  );
}

/** "Ek bilgi kuralları": each follow-up rule, its condition and the questions it opens. */
export function FollowupRulesCard({ t }: { t: Tree }) {
  const labels = new Map(t.items.map((i) => [i.item_id, i.label]));
  return (
    <Card as="section" aria-label="Ek soru kuralları" className="ops-card glass-thick qa-group">
      <CardHeader label="Ek soru kuralları" icon="arrow-right" tone="neutral" meta={`${fmtNumber(t.triggers.length)} kural`} />
      <ul className="qa-rules">
        {t.triggers.map((x) => (
          <li key={x.trigger_id} className={x.state === "off" ? "qa-rule is-off" : "qa-rule"}>
            <div className="qa-rule__head">
              <code>{x.trigger_id}</code>
              <StatusBadge status={x.state === "signed" ? "neutral" : "waiting"} label={TRIGGER_STATE_TR[x.state]} size="sm" />
              {x.lock ? <StatusBadge status="alarm" label={lockTr(x.lock)} size="sm" /> : null}
            </div>
            <p className="ops-sub">Koşul: {conditionTr(x.when)}</p>
            <p className="ops-sub">Açtığı sorular: {x.opens.length ? x.opens.map((id) => labels.get(id) ?? id).join(", ") : "yok"}</p>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** "Kırmızı kurallar": the RED rules and their scripts (locked: a new signed pack revision changes them), and the other signed rules with their staff lines (never a level, owner 2026-12-22). */
export function RedRulesCard({ t }: { t: Tree }) {
  return (
    <Card as="section" aria-label="Karar kuralları" className="ops-card glass-thick qa-group">
      <CardHeader label="Karar kuralları" icon="alert" tone="neutral" meta="Salt okunur" />
      <p className="ops-sub">KIRMIZI kuralları ve betikleri panelden kapatılamaz ve değiştirilemez; değişiklik yeni bir imzalı paket revizyonu gerektirir.</p>
      <h3 className="qa-subhead">KIRMIZI kuralları</h3>
      <ul className="qa-rules">
        {t.rules.red.map((r) => (
          <li key={r.rule_id} className="qa-rule qa-rule--red">
            <div className="qa-rule__head">
              <code>{r.rule_id}</code>
              <StatusBadge status="alarm" label="Kilitli" size="sm" />
            </div>
            <p className="ops-sub">Koşul: {conditionTr(r.when)}</p>
            <p className="ops-sub">
              Betik <code>{r.script_id}</code>: <q>{r.script_text}</q>
            </p>
          </li>
        ))}
      </ul>
      <h3 className="qa-subhead">Ek bilgi kuralları (kırmızı değil)</h3>
      <ul className="qa-rules">
        {t.rules.non_red.map((r) => (
          <li key={r.rule_id} className="qa-rule">
            <code>{r.name}</code>
            <p className="ops-sub">Koşul: {conditionTr(r.when)}</p>
          </li>
        ))}
      </ul>
    </Card>
  );
}
