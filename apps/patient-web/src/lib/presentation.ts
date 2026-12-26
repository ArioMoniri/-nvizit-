import { z } from "./zod";
import { DEPLOYMENTS } from "@/i18n/legal";

/**
 * What the booth shows and plays by setting (`GET /api/v1/booth/presentation`, docs/contracts/onprem-v1.md
 * section 8): the host's intro lines, the colleague, the speaking rate, mascot clips, the pen sound and the
 * view. Every field falls back to its default, so a booth that reads a partial answer still runs.
 */
const Colleague = z.object({
  // Owner request 2026-12-23: video and voice for Viva and Vida (his figure only while he speaks).
  mode: z.enum(["voice_only", "video", "off"]).catch("video").default("video"),
  name: z.string().catch("").default(""),
  handover_line: z.string().catch("").default(""),
  return_line: z.string().catch("").default(""),
});
const Voice = z.object({
  rate_default: z.number().positive().catch(1.2).default(1.2),
  rate_min: z.number().positive().catch(0.8).default(0.8),
  rate_max: z.number().positive().catch(1.6).default(1.6),
  rate_step: z.number().positive().catch(0.1).default(0.1),
  barge_in: z.boolean().catch(true).default(true),
  /** RB-67, "what we heard": a spoken reply stands in the field for the patient to correct or send. */
  confirm_heard: z.boolean().catch(true).default(true),
  /** The longest a spoken answer stays open (seconds; the open story four times as long), whatever is heard. */
  answer_max_s: z.number().int().min(5).max(120).catch(20).default(20),
  /** #429, owner decision 208: with "what we heard" off, how long a spoken option is shown pressed before it goes. */
  heard_pick_ms: z.number().int().min(500).max(5000).catch(1500).default(1500),
  /** #443, owner decision 210: the microphone level (0..1) at which the patient's detected speech stops her voice. */
  barge_level: z.number().min(0.03).max(0.6).catch(0.12).default(0.12),
});
/** Owner decisions 103, 104: the off-screen character's name for the caption ("Vela soruyor"). */
const Vela = z.object({ name: z.string().min(1).catch("Vela").default("Vela") });
const Mascot = z.object({
  enabled: z.boolean().catch(true).default(true),
  clips_enabled: z.boolean().catch(true).default(true),
  /**
   * 3D Viva demo: how the host is drawn. `video` (default): her clips and line videos, as today. `3d`: the
   * real-time 3D figure (stage/avatar3d), her video host standing in wherever 3D cannot run well. `2.5d`: her own
   * picture in layers, moved and lip-synced in real time (stage/avatar25d), with the same stand-in. Not to be
   * switched on for patients before the owner approves the demo.
   */
  renderer: z.enum(["video", "3d", "2.5d"]).catch("video").default("video"),
});
const PenSound = z.object({ enabled: z.boolean().catch(true).default(true), volume: z.number().min(0).max(1).catch(0.15).default(0.15) });
const Ui = z.object({ mode: z.enum(["stage", "chat"]).catch("chat").default("chat") });
/** Research capture (owner decision 86 item 5): offered on the pod only when switched on in the admin panel. */
const Research = z.object({ enabled: z.boolean().catch(false).default(false) });
const Size = z.enum(["normal", "large", "larger"]).catch("normal").default("normal");
/**
 * The stage's answer tiles: the tap clips (owner's idea; on for v1.0.0), and the patient's sizes. The
 * defaults apply until the patient picks (textSize.ts): one control moves the text and the pictures together.
 */
const Stage = z.object({
  icon_animations: z.boolean().catch(true).default(true),
  text_size_default: Size,
  icon_size_default: Size,
});
/**
 * RB-62: new patient words on her notepad, not signed yet (docs/review/rb62-strings.md). Off until the owner
 * signs them; the settings registry gains the key with the signing. Off, the notepad uses signed words only.
 */
const Notepad = z.object({ new_words: z.boolean().catch(false).default(false) });
/** RB-57: the "report a problem" control of the stage view (on by default in the registry, owner decision 121);
 * a booth that cannot read the field keeps it off. */
const Reports = z.object({ enabled: z.boolean().catch(false).default(false) });
const Celebrations = z.object({ level: z.enum(["off", "subtle", "full"]).catch("subtle").default("subtle") });
/** RB-67: the booth's timers (seconds), the read-back's fewer taps and the answer tiles' icons. */
const Booth = z.object({
  idle_s: z.number().int().min(30).max(1800).catch(120).default(120),
  idle_warn_s: z.number().int().min(10).max(120).catch(30).default(30),
  done_reset_s: z.number().int().min(10).max(600).catch(45).default(45),
});
const Readback = z.object({ lean_confirm: z.boolean().catch(false).default(false) });
const Options = z.object({ icons: z.boolean().catch(true).default(true) });
/**
 * The hearing hint and lines of the stage view (`hearing.prompts`): signed, owner decision 162 (2026-12-23), so
 * on unless the pod turns it off (the voice meter itself has no words and is always shown).
 */
const Hearing = z.object({ prompts: z.boolean().catch(true).default(true) });

export const Presentation = z.object({
  version: z.number().optional(),
  /** The api's profile (ONVIZIT_DEPLOYMENT); absent from an older pod, which is on-prem all the same. */
  deployment: z.enum(DEPLOYMENTS).optional().catch(undefined),
  host: z.object({ intro_lines: z.array(z.string()).catch([]).default([]) }).catch({ intro_lines: [] }).default({ intro_lines: [] }),
  /** The host's and the colleague's lines in each other booth language (owner decision 144); `hostLines` picks. */
  languages: z
    .record(z.string(), z.object({ intro_lines: z.array(z.string()).default([]), handover_line: z.string().optional(), return_line: z.string().optional() }))
    .catch({})
    .default({}),
  colleague: Colleague.catch(Colleague.parse({})).default(Colleague.parse({})),
  voice: Voice.catch(Voice.parse({})).default(Voice.parse({})),
  vela: Vela.catch(Vela.parse({})).default(Vela.parse({})),
  mascot: Mascot.catch(Mascot.parse({})).default(Mascot.parse({})),
  pen_sound: PenSound.catch(PenSound.parse({})).default(PenSound.parse({})),
  ui: Ui.catch(Ui.parse({})).default(Ui.parse({})),
  celebrations: Celebrations.catch(Celebrations.parse({})).default(Celebrations.parse({})),
  stage: Stage.catch(Stage.parse({})).default(Stage.parse({})),
  research: Research.catch(Research.parse({})).default(Research.parse({})),
  notepad: Notepad.catch(Notepad.parse({})).default(Notepad.parse({})),
  reports: Reports.catch(Reports.parse({})).default(Reports.parse({})),
  booth: Booth.catch(Booth.parse({})).default(Booth.parse({})),
  readback: Readback.catch(Readback.parse({})).default(Readback.parse({})),
  options: Options.catch(Options.parse({})).default(Options.parse({})),
  hearing: Hearing.catch(Hearing.parse({})).default(Hearing.parse({})),
});
export type Presentation = z.infer<typeof Presentation>;

/**
 * The booth without the endpoint (the cloud product, an older api, a failed read): the chat view, and the
 * defaults of the settings registry for everything else.
 */
export const DEFAULT_PRESENTATION: Presentation = Presentation.parse({});

/**
 * The host's intro and the colleague's two lines in the session language: Turkish from the settings, en/ar/ru
 * from their signed translations (the api sends the signed default's translation for a rewritten colleague
 * line, and leaves out an intro line it has none for): an en/ar/ru patient never hears the Turkish lines.
 */
export function hostLines(p: Presentation, lang: string): { intro_lines: string[]; handover_line: string; return_line: string } {
  if (lang === "tr") return { intro_lines: p.host.intro_lines, handover_line: p.colleague.handover_line, return_line: p.colleague.return_line };
  const own = p.languages[lang];
  return { intro_lines: own?.intro_lines ?? [], handover_line: own?.handover_line ?? "", return_line: own?.return_line ?? "" };
}
