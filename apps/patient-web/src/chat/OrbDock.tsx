"use client";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Icon, VoiceOrb, usePrefersReducedMotion, type VoiceOrbState } from "@onvizit/ui";
import { useI18n } from "@/i18n/context";
import type { PresenceStore } from "@/components/presence";

/** How often the warming hold asks the server whether the model is ready. */
export const AI_POLL_MS = 3_000;

/** Playback level reads for the speaking orb (calm: ~14 a second is plenty). */
const LEVEL_MS = 70;

/**
 * The orb's state: listening wins (the microphone is open, from the composer's presence), then speaking,
 * then thinking; idle otherwise. While listening it follows the mic level, while speaking the playback
 * level (polled here, so only the orb re-renders).
 */
function useOrb(store: PresenceStore, voice: Exclude<VoiceOrbState, "listening">, playback: () => number) {
  const reduced = usePrefersReducedMotion();
  const presence = useSyncExternalStore(store.subscribe, store.get, store.get);
  const state: VoiceOrbState = presence.state === "listening" ? "listening" : voice;
  const [spoken, setSpoken] = useState(0);
  useEffect(() => {
    if (state !== "speaking" || reduced) return;
    const id = window.setInterval(() => setSpoken(playback()), LEVEL_MS);
    return () => window.clearInterval(id);
  }, [state, reduced, playback]);
  const level = reduced ? 0 : state === "listening" ? presence.level : state === "speaking" ? spoken : 0;
  return { state, level };
}

/**
 * The assistant's voice, as a calm living orb beside the composer: idle, listening (mic level),
 * thinking, speaking (playback level). While it speaks the orb is a button: a tap stops it. The state is
 * announced politely in the session language (never what is being said).
 */
export function OrbDock({ store, voice, playback, onStop }: { store: PresenceStore; voice: Exclude<VoiceOrbState, "listening">; playback: () => number; onStop: () => void }) {
  const { t } = useI18n();
  const x = t.chatx;
  const { state, level } = useOrb(store, voice, playback);
  // Only while the booth speaks or listens: idle ("Hazır") and thinking (the typing bubble shows it)
  // leave no orb, so one living orb at most is on screen. The live region stays for announcements.
  const active = state === "speaking" || state === "listening";
  return (
    <div className="pw-orbdock" data-state={state} data-active={active ? "" : undefined}>
      {active ? (
        <span className="pw-orbdock__pill glass-pill">
          <VoiceOrb state={state} level={level} size={30} showLabel={false} labels={x.orb} onInterrupt={state === "speaking" ? onStop : undefined} stopLabel={x.orbStop} />
          <span className="pw-orbdock__state">{x.orb[state]}</span>
          {state === "speaking" ? <span className="pw-orbdock__hint">{x.orbHint}</span> : null}
        </span>
      ) : null}
      <span className="pw-sr-only" aria-live="polite">
        {active ? x.orb[state] : ""}
      </span>
    </div>
  );
}

/**
 * The model is still starting (`ai.state === "warming"`): a calm hold with the orb, a gentle estimate
 * and an invitation to begin the story anyway (the composer stays; the server queues the narrative).
 * Warm words only: no jargon, nothing technical.
 */
export function HoldPanel({ store, etaS, queued }: { store: PresenceStore; etaS: number | null; queued: boolean }) {
  const { t } = useI18n();
  const h = t.chatx.hold;
  const { state, level } = useOrb(store, "idle", zero);
  const eta = etaS == null ? null : etaS <= 45 ? h.etaSoon : h.eta(Math.max(1, Math.round(etaS / 60)));
  return (
    <section className="pw-hold" aria-labelledby="pw-hold-title" data-state={state}>
      <VoiceOrb state={state} level={level} size={168} showLabel={false} labels={{ idle: h.title, listening: t.chatx.orb.listening }} />
      <h2 className="pw-hold__title" id="pw-hold-title">
        {h.title}
      </h2>
      {eta ? (
        <p className="pw-hold__eta" role="status">
          {eta}
        </p>
      ) : null}
      <p className="pw-hold__body">{h.body}</p>
      {queued ? (
        <p className="pw-hold__queued" role="status">
          <Icon name="check" size={22} />
          {h.queued}
        </p>
      ) : null}
    </section>
  );
}

const zero = () => 0;
