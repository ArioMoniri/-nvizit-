import { describe, expect, it } from "vitest";
import { ru } from "@/i18n/ru";

/**
 * Owner decisions 164, 172 and 175: Viva and Vela are women, and every Russian line in which the booth's assistant
 * speaks of herself takes the feminine form, never the masculine and never "(а)". The patient's own words (buttons,
 * attestations) are not the assistant's: they never take a masculine-only form, and the five buttons of owner decision
 * 184 take a gender-neutral wording. The phrases the booth listens for hold both forms on purpose.
 */

/** What the booth listens for: both forms on purpose (the patient may say either). */
const HEARD = [/^voice\.(unknown|notUnderstood)/, /^booth2\.guide\.intents\./];

/** Paths of the patient's own words: a button, an attestation, an answer, or what the booth listens for. */
const PATIENT = [
  /^common\.tired$/,
  /^chat\.(deptYes|deptOther|factNotSaid|fixDone)$/,
  /^child\.childHint$/,
  /^readback\.(stop|attestReadAloud|attestReadTyped|attestKvkk)$/,
  /^stage\.(finished|ready|summary\.tired)$/,
  // The reasons the patient picks in "Sorun bildir" (#328): the patient's own words.
  /^stage\.report\.(not_understood|misheard)$/,
  ...HEARD,
];

/** Every string of the dictionary with its path; templates are filled the way the screens fill them. */
function lines(v: unknown, path: string): [string, string][] {
  if (typeof v === "string") return [[path, v]];
  if (typeof v === "function") {
    for (const args of [["Метка", "значение", ["слово"], true], [3, 7], ["Метка"]]) {
      try {
        return lines((v as (...a: unknown[]) => unknown)(...args), path);
      } catch {
        // the next argument kind
      }
    }
    return [];
  }
  if (v && typeof v === "object") return Object.entries(v).flatMap(([k, x]) => lines(x, path ? `${path}.${k}` : k));
  return [];
}

/** "(а)" after a past form, a masculine-only first-person past ("я записал", "Записал:") or "Готов" alone. */
const MASCULINE = [
  /[а-яё]л\s?\(а\)/iu,
  /(^|[^а-яё])я(\s+(не|это|вас|вам|правильно|совсем|тоже|уже|ещё))*\s+[а-яё]+л(?![а-яё])/iu,
  /(^|[\s«"])записал(?![а-яё])/iu,
  /^готов$/iu,
];

describe("Russian: Viva and Vela speak of themselves in the feminine (decision 175)", () => {
  const assistant = lines(ru, "").filter(([path]) => !PATIENT.some((p) => p.test(path)));

  it("no line of the assistant uses a masculine-only or an \"(а)\" past form of herself", () => {
    const bad = assistant.filter(([, text]) => MASCULINE.some((m) => m.test(text)));
    expect(bad).toEqual([]);
  });

  it("the corrected lines read as signed", () => {
    expect(ru.chat.phrases.ack_short_1).toBe("Спасибо, я записала.");
    expect(ru.chatx.orb.idle).toBe("Готова");
    expect(ru.meds.heard).toBe("Я правильно расслышала?");
    expect(ru.booth2.editRead("Боль", "сильная", ["слово"], false)).toBe("Я поняла так: Боль: сильная. «слово» нет среди вариантов; я записала ваши слова.");
    expect(ru.booth2.editRead("Боль", "сильная", [], true)).toBe("Я поняла так: Боль: сильная. Ваши слова я тоже записала.");
  });

  it("the patient's own buttons have no masculine-only past form; the five of decision 184 no gendered form at all", () => {
    const buttons = lines(ru, "").filter(([path]) => PATIENT.some((p) => p.test(path)) && !HEARD.some((p) => p.test(path)));
    expect(buttons.length).toBeGreaterThanOrEqual(12);
    // "(а)" (or "(пришла)") writes both forms and is kept where it stands; a masculine form alone is not.
    const both = (text: string) => text.replace(/\s?\([а-яё]+\)/giu, "");
    const ANY = [/(^|[^а-яё])я(\s+[а-яё]+){0,3}\s+[а-яё]+(л|ла|лся|лась)(?![а-яё])/iu, /(^|[^а-яё])(сам|сама|готов|готова|устал|устала)(?![а-яё])/iu];
    const masculine = buttons.filter(([, text]) => /\([а-яё]+\)/iu.test(text) ? false : ANY.some((m) => m.test(both(text))));
    expect(masculine).toEqual([]);
    const signed = {
      "stage.finished": "Это всё",
      "stage.ready": "Можно начинать",
      "stage.summary.tired": "Мне тяжело продолжать, давайте закончим",
      "common.tired": "Мне тяжело продолжать, давайте закончим",
      "child.childHint": "Я буду отвечать на вопросы",
    };
    const byPath = Object.fromEntries(buttons);
    for (const [path, text] of Object.entries(signed)) {
      expect(byPath[path], path).toBe(text);
      expect(ANY.some((m) => m.test(text)) || /\([а-яё]+\)/iu.test(text), path).toBe(false);
    }
  });

  it("the check catches the forms it is meant to catch", () => {
    for (const text of ["Спасибо, я записал(а).", "Я не совсем понял.", "Я правильно расслышал?", "Записал: боль.", "Готов", "Я обновил список."])
      expect(MASCULINE.some((m) => m.test(text)), text).toBe(true);
    for (const text of ["Спасибо, я записала.", "Я не совсем поняла.", "Записала: боль.", "Готова", "Вы готовы?", "Пока Ваш врач Вас не вызвал"])
      expect(MASCULINE.some((m) => m.test(text)), text).toBe(false);
  });
});
