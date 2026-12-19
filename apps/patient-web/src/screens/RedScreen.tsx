"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { AlarmTakeover, Button } from "@onvizit/ui";
import { apiUrl } from "@onvizit/ui/runtime";
import { useI18n } from "@/i18n/context";
import { tr } from "@/i18n/tr";
import { redTexts } from "@/lib/localize";
import { useClip } from "@/hooks/useClip";
import type { ScreenProps } from "@/booth/types";
import type { StaffAlert, StaffEntry, StaffHandoff } from "@/lib/schemas";

function line(e: StaffEntry): string {
  return `${e.label_tr ?? e.item_id}: ${e.value_tr ?? "—"}`;
}

/** A red flag said in the story: its label, then the patient's own sentences when the api sent them (r8 F19). */
function alertLine(a: StaffAlert): string {
  const label = a.label_tr ?? a.item_id;
  return a.said_tr ? `${label}: “${a.said_tr}”` : label;
}

/** The story's red flags, one row each: the closing mention first, then every other story "yes" (r8 F2). */
function storyAlerts(handoff: StaffHandoff): string[] {
  const seen = new Set<string>();
  return [...handoff.narrative_alert, ...handoff.story_red_flags]
    .filter((a) => (seen.has(a.item_id) ? false : (seen.add(a.item_id), true)))
    .map(alertLine);
}

/**
 * Staff-only handoff (R2-C2): always Turkish, never read to the patient. What the patient told in the story
 * is shown with the api's "Hasta anlattı (doğrulanmadı)" marking; conflicts are a red flag told in the story
 * and then answered "Hayır". Facts already listed above are not repeated under "told". A fear the patient stated
 * ("bu tümör mü?") is listed last as "Hastanın endişesi". A static staff prompt the api sends (revision 8,
 * A14: the haemodynamic line on a GI RED) is shown verbatim under the heading.
 */
function StaffHandoffBlock({ handoff }: { handoff: StaffHandoff }) {
  const s = tr.staff;
  // RED core (owner instruction 2026-12-12): the core answers have their own row; not repeated below.
  const core = new Set(handoff.core.map((e) => e.item_id));
  const shown = new Set<string>([
    ...core,
    ...(handoff.trigger?.items ?? []).map((e) => e.item_id),
    ...handoff.medicines.map((e) => e.item_id),
    ...[handoff.complaint, handoff.age, handoff.sex].filter((e): e is StaffEntry => e !== null).map((e) => e.item_id),
  ]);
  const rest = handoff.told.filter((e) => !shown.has(e.item_id));
  const ageSex = [handoff.age, handoff.sex].filter((e): e is StaffEntry => e !== null && !core.has(e.item_id));
  const status = handoff.core_status === "asking" ? s.handoffCoreAsking : handoff.core_status ? s.handoffCoreEnded[handoff.core_status] : null;
  const rows: [string, string[]][] = [
    [s.handoffTrigger, (handoff.trigger?.items ?? []).map(line)],
    [s.handoffCore, handoff.core.length ? [...(status ? [status] : []), ...handoff.core.map(line)] : []],
    [s.handoffComplaint, handoff.complaint ? [line(handoff.complaint)] : []],
    [s.handoffMedicines, handoff.medicines.filter((e) => !core.has(e.item_id)).map(line)],
    [s.handoffAgeSex, ageSex.map(line)],
    [s.handoffAlert, storyAlerts(handoff)],
    [s.handoffConflicts, handoff.conflicts.map((c) => `${c.label_tr ?? c.item_id}: ${c.text_tr}`)],
    [s.handoffTold, rest.map(line)],
    [s.handoffConcerns, handoff.concerns.map((c) => c.text_tr)],
    [s.handoffLists, handoff.lists.flatMap((l) => l.entries.map((e) => `${l.label_tr ?? l.item_id}: ${e.line_tr} (${e.decision_tr})`))],
  ];
  return (
    <section className="pw-red__staff pw-red__handoff" aria-label={s.handoffTitle} lang="tr" dir="ltr">
      <p className="pw-red__staff-label">{s.handoffTitle}</p>
      <p className="pw-red__staff-label">{s.handoffUnverified}</p>
      {handoff.prompts.map((p) => (
        <p key={p.code} className="pw-red__staff-prompt">
          {p.text_tr}
        </p>
      ))}
      <dl>
        {rows
          .filter(([, lines]) => lines.length > 0)
          .map(([title, lines]) => (
            <div key={title}>
              <dt className="pw-red__staff-label">{title}</dt>
              {lines.map((l) => (
                <dd key={l}>{l}</dd>
              ))}
            </div>
          ))}
      </dl>
    </section>
  );
}

/**
 * P7 Acil — full-screen calm red takeover with the verbatim RED script in the session language.
 * No playful motion. The booth stays here until staff signs in to acknowledge. Staff parts (the
 * Turkish copy of the script in non-Turkish sessions, the acknowledgement link) are always Turkish.
 */
export default function RedScreen({ state }: ScreenProps) {
  const { t, lang } = useI18n();
  const red = state.red;
  const text = red ? redTexts(red, lang) : null;
  const { play } = useClip();
  const stored = red?.clip_url ?? null;
  const said = text ? text.patient : t.red.body;
  // Always spoken: the stored clip, else the script through dynamic TTS in the session language.
  const [spoken, setSpoken] = useState<string | null>(null);
  const url = stored ?? spoken;

  useEffect(() => {
    if (stored) {
      play(stored);
      return;
    }
    let live = true;
    api.tts(said, lang).then(
      (r) => {
        if (!live || !r.clip_url) return;
        setSpoken(r.clip_url);
        play(r.clip_url);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [stored, said, lang, play]);

  return (
    <main className="pw-red">
      <AlarmTakeover
        title={t.red.title}
        message={
          <>
            <p className="pw-red__script">{said}</p>
            {lang !== "tr" ? (
              <div className="pw-red__staff" lang="tr" dir="ltr">
                <p className="pw-red__staff-label">{tr.staff.redCopy}</p>
                <p>{text?.staff ?? tr.red.body}</p>
              </div>
            ) : null}
            {red?.staff_handoff ? <StaffHandoffBlock handoff={red.staff_handoff} /> : null}
          </>
        }
        actions={
          <>
            {url ? (
              <Button variant="secondary" size="booth" onClick={() => play(url)}>
                {t.red.replay}
              </Button>
            ) : null}
            <a className="ov-btn ov-btn--secondary ov-btn--booth" href={apiUrl("/bff/auth/login?intent=red_ack")} lang="tr" dir="ltr">
              <span className="ov-btn__label">{tr.staff.redAck}</span>
            </a>
          </>
        }
      />
    </main>
  );
}
