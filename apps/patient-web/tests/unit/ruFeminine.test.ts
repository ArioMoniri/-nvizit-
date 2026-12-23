import { describe, expect, it } from "vitest";
import { ru } from "@/i18n/ru";

/**
 * Owner decisions 164, 172 and 175: Viva and Vela are women, and every Russian line in which the booth's assistant
 * speaks of herself takes the feminine form, never the masculine and never "(а)". The patient's own words (buttons,
 * attestations, the phrases the booth listens for) are not the assistant's and are left out here.
 */

/** Paths of the patient's own words: a button, an attestation, an answer, or what the booth listens for. */
const PATIENT = [
  /^common\.tired$/,
  /^chat\.(deptYes|deptOther|factNotSaid|fixDone)$/,
  /^child\.childHint$/,
  /^readback\.(stop|attestReadAloud|attestReadTyped|attestKvkk)$/,
  /^stage\.(finished|ready|summary\.tired)$/,
  /^voice\.(unknown|notUnderstood)/,
  /^booth2\.guide\.intents\./,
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

  it("the check catches the forms it is meant to catch", () => {
    for (const text of ["Спасибо, я записал(а).", "Я не совсем понял.", "Я правильно расслышал?", "Записал: боль.", "Готов", "Я обновил список."])
      expect(MASCULINE.some((m) => m.test(text)), text).toBe(true);
    for (const text of ["Спасибо, я записала.", "Я не совсем поняла.", "Записала: боль.", "Готова", "Вы готовы?", "Пока Ваш врач Вас не вызвал"])
      expect(MASCULINE.some((m) => m.test(text)), text).toBe(false);
  });
});
