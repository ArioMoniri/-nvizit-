import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SessionRunner } from "@/booth/BoothApp";
import { errorText } from "@/booth/errors";
import IdentityScreen from "@/screens/IdentityScreen";
import { DICTS, LANGS, toLang } from "@/i18n";
import { I18nProvider } from "@/i18n/context";
import { DEPLOYMENTS } from "@/i18n/legal";
import { fmtDayMonth, fmtNumber, fmtTime } from "@/i18n/format";
import { STAFF_KEYS, tr } from "@/i18n/tr";
import { ApiError } from "@/lib/api";
import { consentText, researchText, sha256Hex } from "@/lib/consentText";
import { markIntroSeen } from "@/lib/intro";
import { departmentName, redTexts, termsVersionFor } from "@/lib/localize";
import { Department, RedScript, type BoothContext } from "@/lib/schemas";
import { matchSpoken, parseDecimal } from "@/lib/voiceMatch";
import ctx from "../fixtures/context_session.json";
import staffCtx from "../fixtures/context_staff.json";
import startSession from "../fixtures/start_session.json";

const booth = ctx as BoothContext;
const sid = booth.session_id ?? "";

async function stateFixture(name: string) {
  return structuredClone((await import(`../fixtures/states/${name}.json`)).default) as Record<string, unknown>;
}

function mockFetch(routes: Record<string, unknown>, fallback?: unknown) {
  const calls: { url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, body: typeof init?.body === "string" ? JSON.parse(init.body) : null });
    const key = Object.keys(routes).find((k) => url.endsWith(k));
    const body = key ? routes[key] : fallback;
    if (body instanceof Response) return body;
    return new Response(JSON.stringify(body), { status: url.endsWith("/booth/sessions") ? 201 : 200, headers: { "content-type": "application/json" } });
  });
  return calls;
}

/** Every key path of a dictionary, with the value's kind (`fn`, `arr:<n>`, `str`). */
function shape(v: unknown, path = ""): string[] {
  if (typeof v === "function") return [`${path}:fn`];
  if (Array.isArray(v)) return [`${path}:arr:${v.length}`];
  if (v && typeof v === "object") return Object.entries(v).flatMap(([k, x]) => shape(x, path ? `${path}.${k}` : k));
  return [`${path}:str`];
}

const patientOnly = (d: object) => Object.fromEntries(Object.entries(d).filter(([k]) => !(STAFF_KEYS as readonly string[]).includes(k)));
const patientTr = patientOnly(tr);

describe("dictionaries", () => {
  it.each(LANGS)("%s has exactly the Turkish patient keys (same arrays, same functions)", (lang) => {
    const own = shape(patientOnly(DICTS[lang])).sort();
    // Voice word lists are per language: their length may differ.
    const norm = (xs: string[]) => xs.map((x) => (x.startsWith("voice.") ? x.replace(/:arr:\d+$/, ":arr") : x));
    expect(norm(own)).toEqual(norm(shape(patientTr).sort()));
  });

  it.each(["en", "ar", "ru"] as const)("%s is translated: no Turkish-only letters left", (lang) => {
    const strings: string[] = [];
    const walk = (v: unknown) => {
      if (typeof v === "string") strings.push(v);
      else if (typeof v === "function") strings.push(String((v as (...a: unknown[]) => string)(3, 7)));
      else if (v && typeof v === "object") Object.values(v).forEach(walk);
    };
    walk(DICTS[lang]);
    expect(strings.filter((s) => /[ğşıİĞŞ]/.test(s))).toEqual([]);
  });

  it.each(["en", "ar", "ru"] as const)("%s translates every patient string (none left as the Turkish one)", (lang) => {
    // Names and units that read the same in every language; every other string must be the language's own.
    const same = new Set(["platform", "chat.assistant", "stage.host", "stage.brand", "meds.units.mcg", "meds.units.tablet", "medClarify.shape.oval", "textSize.both.names[0]"]);
    const flat = (v: unknown, path = "", out: Record<string, string> = {}): Record<string, string> => {
      if (typeof v === "string") out[path] = v;
      else if (typeof v === "function") {
        try {
          out[path] = String((v as (...a: unknown[]) => string)(3, 7, "X"));
        } catch {
          // a template that needs a list argument: its fixed words are checked by the shape test
        }
      } else if (Array.isArray(v)) v.forEach((x, i) => flat(x, `${path}[${i}]`, out));
      else if (v && typeof v === "object") Object.entries(v).forEach(([k, x]) => flat(x, path ? `${path}.${k}` : k, out));
      return out;
    };
    const turkish = flat(patientTr);
    const own = flat(patientOnly(DICTS[lang]));
    // A sign-off record (who signed a legal text) is metadata, not patient text.
    const left = Object.keys(turkish).filter((k) => !same.has(k) && !k.includes(".signoff.") && own[k] === turkish[k] && /\p{L}{3,}/u.test(turkish[k]!));
    expect(left).toEqual([]);
  });

  it("Arabic addresses the patient in the formal plural, never the singular (owner decision 157)", () => {
    // Singular second-person markers: imperatives, "you", and the singular pronoun on the words the booth
    // uses most. The patient's own words (the voice word lists) are what a patient may say: left out.
    const markers = ["يمكنك", "ويمكنك", "لك", "بك", "أنت", "معك", "إليك", "عليك", "لديك", "اكتب", "المس", "اضغط", "فاضغط", "فالمس", "اختر", "ابحث", "راجع", "استمع", "حاول", "اقرأ", "ابدأ", "أدخل", "اطلب", "ضع", "أجب", "تحدّث", "تقلق", "ملخصك", "موعدك", "طبيبك", "إجابتك", "إجاباتك", "هويتك", "صوتك", "اسمك", "رعايتك", "سلامتك", "معلوماتك", "كلماتك", "مقابلتك", "شكواك", "فضلك"];
    const word = new RegExp(`(?<![\\u0621-\\u064A])(${markers.join("|")})(?![\\u0621-\\u064A\\u064B-\\u0652])`);
    const strings: [string, string][] = [];
    const walk = (v: unknown, path: string) => {
      if (path === "voice" || path.startsWith("voice.")) return;
      if (typeof v === "string") strings.push([path, v]);
      else if (typeof v === "function") {
        try {
          strings.push([path, String((v as (...a: unknown[]) => string)("X", "Y", 3))]);
        } catch {
          // a template that needs a list argument
        }
      } else if (Array.isArray(v)) v.forEach((x, i) => walk(x, `${path}[${i}]`));
      else if (v && typeof v === "object") Object.entries(v).forEach(([k, x]) => walk(x, path ? `${path}.${k}` : k));
    };
    walk(patientOnly(DICTS.ar), "");
    // The read-the-help words the patient says to the booth ("why", "repeat") are theirs too.
    const said = (path: string) => /(^|\.)(why|repeat|notUnderstood)\[/.test(path);
    expect(strings.filter(([path, text]) => !said(path) && word.test(text)).map(([path, text]) => `${path}: ${text}`)).toEqual([]);
  });

  it("legal texts keep one sentence per Turkish sentence", () => {
    for (const lang of LANGS) {
      for (const d of DEPLOYMENTS) {
        expect(DICTS[lang].legal[d].consent.text).toHaveLength(tr.legal[d].consent.text.length);
        expect(DICTS[lang].legal[d].consent.short).toHaveLength(tr.legal[d].consent.short.length);
        expect(DICTS[lang].legal[d].research.details).toHaveLength(tr.legal[d].research.details.length);
      }
    }
  });

  it("unknown or missing session languages fall back to Turkish", () => {
    expect(toLang(undefined)).toBe("tr");
    expect(toLang("de")).toBe("tr");
    expect(toLang("ar")).toBe("ar");
  });
});

describe("consent text hashing follows the displayed language", () => {
  it("hashes differ per language and Turkish keeps its version", async () => {
    const hashes = await Promise.all(LANGS.map((l) => sha256Hex(consentText("health_data_processing", "cloud", DICTS[l]))));
    expect(new Set(hashes).size).toBe(LANGS.length);
    expect(consentText("health_data_processing", "cloud")).toBe(consentText("health_data_processing", "cloud", tr));
    expect(researchText("cloud", DICTS.en)).toContain(DICTS.en.legal.cloud.research.consent);
    expect(termsVersionFor("kvkk-aydinlatma-v2", "tr")).toBe("kvkk-aydinlatma-v2");
    expect(termsVersionFor("kvkk-aydinlatma-v2", "ar")).toBe("kvkk-aydinlatma-v2:ar");
  });

  it("an English session posts the English text hash and a versioned terms id", async () => {
    markIntroSeen(sid);
    const consent = { ...(await stateFixture("consent")), language: "en" };
    const calls = mockFetch({}, consent);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    await screen.findByRole("heading", { level: 1, name: DICTS.en.consent.title });
    // The label wraps its hint too; the health checkbox is the first.
    await userEvent.click(screen.getAllByRole("checkbox")[0]!);
    await userEvent.click(screen.getByRole("button", { name: DICTS.en.consent.accept }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/consent"))).toBe(true));
    const body = calls.find((c) => c.url.endsWith("/consent"))!.body as { terms_version: string; text_sha256: Record<string, string> };
    expect(body.terms_version).toBe("kvkk-aydinlatma-v2:en");
    expect(body.text_sha256.health_data_processing).toBe(await sha256Hex(consentText("health_data_processing", "cloud", DICTS.en)));
  });
});

describe("language selector on P2 (staff)", () => {
  const four = [
    { code: "tr", name: "Türkçe", dir: "ltr", reviewed: true },
    { code: "en", name: "English", dir: "ltr", reviewed: true },
    { code: "ar", name: "العربية", dir: "rtl", reviewed: false },
    { code: "ru", name: "Русский", dir: "ltr", reviewed: false },
  ];
  const started = startSession;

  async function fill() {
    await userEvent.type(screen.getByLabelText("Ad"), "Deniz");
    await userEvent.type(screen.getByLabelText("Soyad"), "Kaya");
    await userEvent.type(screen.getByLabelText("Protokol numarası"), "123");
  }

  it("is a labelled radiogroup of the api's languages, Turkish by default, draft marked; the choice starts the session", async () => {
    const calls = mockFetch({ "/booth/languages": four, "/booth/sessions": started });
    const onStarted = vi.fn();
    render(<IdentityScreen booth={staffCtx as BoothContext} onStarted={onStarted} />);
    const group = await screen.findByRole("radiogroup", { name: "Hastanın dili" });
    const radios = within(group).getAllByRole("radio");
    expect(radios.map((r) => r.textContent)).toEqual(["Türkçe", "English", "العربيةtaslak çeviri", "Русскийtaslak çeviri"]);
    expect(within(group).getByRole("radio", { checked: true })).toHaveTextContent("Türkçe");
    // Arrow keys move the selection (one tab stop).
    radios[0]!.focus();
    await userEvent.keyboard("{ArrowRight}");
    expect(within(group).getByRole("radio", { checked: true })).toHaveTextContent("English");
    await userEvent.click(within(group).getByRole("radio", { name: /العربية/ }));
    await fill();
    await userEvent.click(screen.getByRole("button", { name: "Oturumu başlat" }));
    await waitFor(() => expect(onStarted).toHaveBeenCalledWith(sid));
    expect(calls.find((c) => c.url.endsWith("/booth/sessions"))!.body).toEqual({ first_name: "Deniz", last_name: "Kaya", protocol_no: "123", language: "ar", booked_department: null });
  });

  it("with only Turkish enabled (or no language list) it is a label, and the session starts in Turkish", async () => {
    const calls = mockFetch({ "/booth/languages": new Response("{}", { status: 404 }), "/booth/sessions": started });
    render(<IdentityScreen booth={staffCtx as BoothContext} onStarted={() => undefined} />);
    await screen.findByRole("heading", { name: "Hasta bilgileri" });
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(screen.getByText("Türkçe")).toBeInTheDocument();
    await fill();
    await userEvent.click(screen.getByRole("button", { name: "Oturumu başlat" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith("/booth/sessions"))).toBe(true));
    expect((calls.find((c) => c.url.endsWith("/booth/sessions"))!.body as { language: string }).language).toBe("tr");
  });
});

describe("RTL and the document language", () => {
  it("an Arabic session renders right-to-left with Arabic chrome and the server's Arabic question", async () => {
    const q = await stateFixture("question_1");
    q.language = "ar";
    (q.question as Record<string, unknown>).text_tr = "هل ينتشر الألم إلى ذراعك أو فكك أو ظهرك؟";
    mockFetch({}, q);
    const { unmount } = render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByText("هل ينتشر الألم إلى ذراعك أو فكك أو ظهرك؟", { selector: ".pw-bubble__text" })).toBeInTheDocument();
    await waitFor(() => expect(document.documentElement.dir).toBe("rtl"));
    expect(document.documentElement.lang).toBe("ar");
    expect(screen.getByRole("button", { name: "نعم" })).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "خيارات أخرى" }));
    expect(await screen.findByRole("button", { name: "تكبير النص" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "لا أعرف" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "رسالتكم" })).toHaveAttribute("placeholder", "اكتبوا هنا");
    // Patients never see the draft-translation marker.
    expect(screen.queryByText("taslak çeviri")).toBeNull();
    unmount();
    // Staff screens are Turkish, left-to-right.
    render(
      <I18nProvider lang="tr">
        <p>P2</p>
      </I18nProvider>,
    );
    expect(document.documentElement.dir).toBe("ltr");
    expect(document.documentElement.lang).toBe("tr");
  });

  it("the consent screen shows the session language (fixed), in the patient's language", async () => {
    markIntroSeen(sid);
    mockFetch({}, { ...(await stateFixture("consent")), language: "ru" });
    render(<SessionRunner booth={booth} sessionId={sid} />);
    expect(await screen.findByRole("heading", { level: 1, name: DICTS.ru.consent.title })).toBeInTheDocument();
    expect(screen.getByText("Русский")).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup", { name: DICTS.ru.language.label })).toBeNull();
    await waitFor(() => expect(document.documentElement.lang).toBe("ru"));
    expect(document.documentElement.dir).toBe("ltr");
  });

  it("RED: the patient reads the script in their language; staff get the Turkish copy and a Turkish link", async () => {
    const red = await stateFixture("red");
    red.language = "ar";
    red.red = { script_id: "x", text: "يُرجى البقاء في مكانك.", text_tr: "Lütfen yerinizden kalkmayın.", clip_url: null };
    mockFetch({}, red);
    render(<SessionRunner booth={booth} sessionId={sid} />);
    const dlg = await screen.findByRole("alertdialog");
    expect(within(dlg).getByText("يُرجى البقاء في مكانك.")).toBeInTheDocument();
    const staff = within(dlg).getByText("Lütfen yerinizden kalkmayın.");
    expect(staff.closest("[lang]")).toHaveAttribute("lang", "tr");
    expect(within(dlg).getByRole("link", { name: "Görevli onayı" })).toHaveAttribute("lang", "tr");
  });
});

describe("localized helpers", () => {
  it("RED texts from older and newer api shapes", () => {
    const old = RedScript.parse({ script_id: "a", text_tr: "Türkçe metin" });
    expect(redTexts(old, "tr")).toEqual({ patient: "Türkçe metin", staff: "Türkçe metin" });
    expect(redTexts(old, "ar")).toEqual({ patient: "Türkçe metin", staff: null });
    expect(redTexts(RedScript.parse({ script_id: "a", text: "عربي", text_tr: "Türkçe" }), "ar")).toEqual({ patient: "عربي", staff: "Türkçe" });
    expect(redTexts(RedScript.parse({ script_id: "a", text_tr: "عربي", staff_text_tr: "Türkçe" }), "ar")).toEqual({ patient: "عربي", staff: "Türkçe" });
    expect(RedScript.safeParse({ script_id: "a" }).success).toBe(false);
  });

  it("department names use the api's localized name when sent", () => {
    const d = { code: "kardiyoloji", name_tr: "Kardiyoloji", names: { en: "Cardiology" } };
    expect(departmentName(d, "en")).toBe("Cardiology");
    expect(departmentName(d, "ru")).toBe("Kardiyoloji");
    expect(departmentName(d, "tr")).toBe("Kardiyoloji");
  });

  it("errors: Turkish server messages only on Turkish screens", () => {
    const e = new ApiError(409, "conflict", "Türkçe sunucu mesajı", false);
    expect(errorText(e)).toBe("Türkçe sunucu mesajı");
    expect(errorText(e, DICTS.en)).toBe(DICTS.en.common.errorGeneric);
    expect(errorText(new ApiError(0, "network", null, true), DICTS.ar)).toBe(DICTS.ar.common.errorNetwork);
  });

  it("errors: the server's `message` in the session language is preferred on that language's screens", async () => {
    const { createApi } = await import("@/lib/api");
    const body = { error: { code: "invalid_answer", message_tr: "Geçersiz yanıt.", message: "Invalid answer.", language: "en", retryable: false } };
    const fetcher = async () => new Response(JSON.stringify(body), { status: 422, headers: { "content-type": "application/json" } });
    const e = await createApi(fetcher as typeof fetch).state("s").catch((x: unknown) => x);
    expect(errorText(e, DICTS.en)).toBe("Invalid answer.");
    expect(errorText(e, DICTS.ar)).toBe(DICTS.ar.common.errorGeneric);
    expect(errorText(e)).toBe("Geçersiz yanıt.");
  });

  it("department names: null translations fall back to Turkish", () => {
    const d = Department.parse({ code: "noroloji", name_tr: "Nöroloji", names: { en: "Neurology", ar: null, ru: null } });
    expect(departmentName(d, "en")).toBe("Neurology");
    expect(departmentName(d, "ar")).toBe("Nöroloji");
  });

  it("numbers and times use Western digits in every language", () => {
    expect(fmtNumber(37.5, "tr")).toBe("37,5");
    expect(fmtNumber(37.5, "en")).toBe("37.5");
    expect(fmtNumber(37.5, "ar")).toBe("37.5");
    expect(fmtNumber(37.5, "ru")).toBe("37,5");
    expect(fmtTime("2026-12-10T11:20:00Z", "ar")).toBe("14:20");
    expect(fmtDayMonth("2026-12-10T11:20:00Z", "ar")).toMatch(/^10 /);
  });

  it("spoken answers match in the session language", () => {
    const q = { item_id: "x", kind: "yes_no", text_tr: "", help_tr: null, options: [], unit: null, allow_skip: false, allow_unknown: true, tier: "T1", clip_url: null, group_id: null, min: null, max: null } as const;
    expect(matchSpoken({ ...q, options: [] }, "Yes, it does", DICTS.en, "en")).toBe("yes");
    expect(matchSpoken({ ...q, options: [] }, "I don't know", DICTS.en, "en")).toBe("unknown");
    expect(matchSpoken({ ...q, options: [] }, "Нет", DICTS.ru, "ru")).toBe("no");
    expect(matchSpoken({ ...q, options: [] }, "نعم", DICTS.ar, "ar")).toBe("yes");
    expect(parseDecimal("37.5", "en")).toBe(37.5);
    expect(parseDecimal("37,5", "ru")).toBe(37.5);
    expect(parseDecimal("37.5")).toBeNull(); // Turkish: ambiguous, the field asks
  });
});
