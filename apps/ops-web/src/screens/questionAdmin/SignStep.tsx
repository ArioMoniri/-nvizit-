"use client";
import { Button } from "@/components/ui";
import { fmtDateTime } from "@onvizit/ui/format";
import { useId, useState, type ReactNode } from "react";

type Props = {
  title: string;
  /** What is signed: the diff the clinician reads. */
  children: ReactNode;
  /** The signer's role, as recorded. */
  role: string;
  /** The hash recorded with the signature (approved_sha256). */
  sha256: string;
  facts?: { label: string; value: ReactNode }[];
  /** A red-flag question: the warning must be read and acknowledged to sign. */
  redFlag?: boolean;
  /** Protocol checks that failed: the draft cannot be signed. */
  problems?: string[];
  busy?: boolean;
  onSign: (redFlagAcknowledged: boolean) => void;
  onCancel: () => void;
  now?: () => Date;
};

/** The explicit sign step: the diff, the signer's role, the time and the hash that will be recorded, the
 * red-flag warning where it applies, and a statement the clinician ticks before signing. */
export function SignStep({ title, children, role, sha256, facts = [], redFlag = false, problems = [], busy = false, onSign, onCancel, now = () => new Date() }: Props) {
  const [read, setRead] = useState(false);
  const [ack, setAck] = useState(false);
  const titleId = useId();
  const blocked = problems.length > 0;
  return (
    <div className={redFlag ? "qa-sign qa-sign--red" : "qa-sign"} role="group" aria-labelledby={titleId}>
      <p id={titleId} className="qa-sign__title">
        {title}
      </p>
      {redFlag ? (
        <p className="qa-sign__warning" role="note">
          Uyarı: bu bir kırmızı bayrak sorusu. Yeni metin aynı tıbbi anlamı korumalı; hasta bu soruya verdiği yanıtla acil durumu bildirir. Kırmızı bayrak sorusu panelden kapatılamaz.
        </p>
      ) : null}
      <div className="qa-sign__diff">{children}</div>
      <dl className="ops-kv">
        <dt>İmzalayan rol</dt>
        <dd>{role}</dd>
        <dt>Zaman</dt>
        <dd>{fmtDateTime(now().toISOString())}</dd>
        <dt>Özet (approved_sha256)</dt>
        <dd>
          <code className="qa-sign__hash">{sha256}</code>
        </dd>
        {facts.map((f) => (
          <FactRow key={f.label} label={f.label} value={f.value} />
        ))}
      </dl>
      {blocked ? (
        <div role="alert" className="qa-sign__problems">
          <p>Protokol denetimleri geçmedi; bu taslak imzalanamaz:</p>
          <ul>
            {problems.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </div>
      ) : null}
      <label className="qa-check">
        <input type="checkbox" checked={read} disabled={blocked} onChange={(e) => setRead(e.target.checked)} />
        Farkı okudum; klinisyen olarak bu değişikliği imzalıyorum.
      </label>
      {redFlag ? (
        <label className="qa-check">
          <input type="checkbox" checked={ack} disabled={blocked} onChange={(e) => setAck(e.target.checked)} />
          Kırmızı bayrak uyarısını okudum.
        </label>
      ) : null}
      <div className="ops-actions">
        <Button variant="primary" disabled={busy || blocked || !read || (redFlag && !ack)} onClick={() => onSign(redFlag && ack)}>
          İmzala
        </Button>
        <Button variant="tertiary" disabled={busy} onClick={onCancel}>
          Vazgeç
        </Button>
      </div>
    </div>
  );
}

function FactRow({ label, value }: { label: string; value: ReactNode }) {
  return (
    <>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </>
  );
}
