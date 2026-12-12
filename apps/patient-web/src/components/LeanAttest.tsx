"use client";
import { Icon } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";

/**
 * ONVIZIT_LEAN_CONFIRM: the read-back's three statements, shown in full as what the one "Onaylıyorum ve
 * imzalıyorum" says (no checkbox each). The statements are the signed attestation strings; only the intro
 * line is new (draft). Sent as all three attestations with the signature, exactly as the checkboxes were.
 */
export function LeanAttest({ aloud, disabled }: { aloud: boolean; disabled: boolean }) {
  const { t } = useI18n();
  const r = t.readback;
  const items = [aloud ? r.attestReadAloud : r.attestReadTyped, r.attestContent, r.attestKvkk];
  return (
    <section className="pw-fieldset pw-lean-attest" aria-labelledby="lean-attest-title" data-disabled={disabled || undefined}>
      <h2 id="lean-attest-title" className="pw-card-title">
        {r.leanAttestIntro}
      </h2>
      <ul className="pw-stack pw-lean-attest__list" aria-labelledby="lean-attest-title">
        {items.map((text) => (
          <li key={text} className="pw-choice glass pw-lean-attest__item">
            <Icon name="check" size={22} aria-hidden="true" />
            <span>{text}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
