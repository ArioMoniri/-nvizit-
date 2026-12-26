"use client";
import { useI18n } from "@/i18n/context";
import type { MicFault, MicFaultInfo } from "@/hooks/useStt";
import { GlassButton, GlassNotice } from "./GlassUi";

const KEY: Record<MicFault, "denied" | "noDevice" | "busy" | "consent" | "relay" | "noSpeech"> = {
  denied: "denied",
  no_device: "noDevice",
  busy: "busy",
  consent: "consent",
  relay: "relay",
  no_speech: "noSpeech",
};
/** A fault the patient (or a second try) can clear: "Tekrar dene" is offered beside typing. */
const RETRY: ReadonlySet<MicFault> = new Set(["busy", "relay"]);

/**
 * Why the booth cannot hear the patient, one state per fault (hooks/useStt.ts `MicFault`), on the glass +
 * squircle system. Typing is always offered; "Tekrar dene" where a second try can work. The fault's code and
 * trace id are in the booth event log only (`data-trace`), never in the text.
 */
export function MicNotice({ info, onType, onRetry }: { info: MicFaultInfo; onType: () => void; onRetry: () => void }) {
  const { t } = useI18n();
  const m = t.boothErrors.mic;
  const copy = m[KEY[info.fault]];
  return (
    <GlassNotice
      className="sg-micerr"
      alert={info.fault !== "no_speech"}
      data-fault={info.fault}
      data-trace={info.trace}
      title={copy.title}
      body={copy.body}
      actions={
        <>
          <GlassButton tone="primary" icon="kbd" data-action="type" onClick={onType}>
            {m.type}
          </GlassButton>
          {RETRY.has(info.fault) ? (
            <GlassButton tone="quiet" icon="mic" data-action="retry" onClick={onRetry}>
              {m.retry}
            </GlassButton>
          ) : null}
        </>
      }
    />
  );
}
