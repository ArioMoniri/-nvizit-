/**
 * Turkish numbers as words and as digits, both ways (the booth's copy of
 * packages/protocols onvizit_protocols.numbers_tr). The speech-to-text endpoint writes "0 ile 10", "7",
 * "39" where the line and the patient say "sıfır ile on", "yedi", "otuz dokuz"; answers are read
 * through here so both forms mean the same.
 *
 * Conservative: a run of number words is one number when written largest part first ("iki yüz otuz
 * dokuz" is 239); a unit after a unit starts the next one ("bir yetmiş beş" is 1 | 75); a lone "bir" is
 * the article and stays a word; suffixed words ("yedide", "onda") stay as they are.
 */

const UNITS: Record<string, number> = { sıfır: 0, bir: 1, iki: 2, üç: 3, dört: 4, beş: 5, altı: 6, yedi: 7, sekiz: 8, dokuz: 9 };
const TENS: Record<string, number> = { on: 10, yirmi: 20, otuz: 30, kırk: 40, elli: 50, altmış: 60, yetmiş: 70, seksen: 80, doksan: 90 };
const SCALES: Record<string, number> = { bin: 1_000, milyon: 1_000_000, milyar: 1_000_000_000 };
const ONES = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"];
const TENS_W = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"];
const TRAIL = /[.,;:!?…"')]+$/u;

const lower = (s: string) => s.toLocaleLowerCase("tr-TR");
const isNumberWord = (w: string) => w in UNITS || w in TENS || w === "yüz" || w in SCALES;

/** Read number words from `words[i]` on; the value and where the number ends. */
function readRun(words: readonly string[], i: number): { value: number; end: number; lone: boolean } {
  let total = 0;
  let group = 0;
  let last: "unit" | "ten" | "hundred" | "scale" | null = null;
  let lead = false;
  let scale: number | null = null;
  let j = i;
  for (; j < words.length; j++) {
    const w = words[j]!;
    if (w in UNITS) {
      if (last === "unit") break;
      lead = last === null || last === "scale";
      group += UNITS[w]!;
      last = "unit";
    } else if (w in TENS) {
      if (last === "unit" || last === "ten") break;
      group += TENS[w]!;
      last = "ten";
    } else if (w === "yüz") {
      if (last === "ten" || last === "hundred" || (last === "unit" && !lead)) break;
      group = last === "unit" ? group * 100 : group + 100;
      last = "hundred";
    } else if (w in SCALES) {
      const s = SCALES[w]!;
      if (scale !== null && s >= scale) break;
      total += (group || 1) * s;
      group = 0;
      last = "scale";
      scale = s;
    } else break;
  }
  return { value: total + group, end: j, lone: j === i + 1 && words[i] === "bir" };
}

/** `text` with every spelled number in digits (decimal comma); other words keep their case and punctuation. */
export function wordsToDigits(text: string): string {
  const pieces = text.split(/(\s+)/);
  const out: string[] = [];
  for (let i = 0; i < pieces.length; ) {
    const core = lower(pieces[i]!.replace(TRAIL, ""));
    if (!isNumberWord(core)) {
      out.push(pieces[i]!);
      i += 1;
      continue;
    }
    // The run of number words from here to the first punctuation mark (with "buçuk" / "virgül").
    const cores: string[] = [];
    let end = i;
    let tail = "";
    for (let j = i; j < pieces.length; j += 2) {
      const w = lower(pieces[j]!.replace(TRAIL, ""));
      if (!(isNumberWord(w) || (cores.length > 0 && (w === "buçuk" || w === "virgül")))) break;
      cores.push(w);
      end = j;
      tail = pieces[j]!.slice(pieces[j]!.replace(TRAIL, "").length);
      if (tail) break;
    }
    if (cores.at(-1) === "virgül") {
      cores.pop();
      end -= 2;
      tail = "";
    }
    const said: string[] = [];
    for (let k = 0; k < cores.length; ) {
      const run = readRun(cores, k);
      if (run.end === k) {
        said.push(cores[k]!);
        k += 1;
        continue;
      }
      let value = String(run.value);
      let next = run.end;
      if (cores[next] === "buçuk") {
        value = `${run.value},5`;
        next += 1;
      } else if (cores[next] === "virgül" && cores[next + 1]! in UNITS) {
        let frac = "";
        next += 1;
        while (next < cores.length && cores[next]! in UNITS) frac += String(UNITS[cores[next++]!]);
        value = `${run.value},${frac}`;
      }
      said.push(run.lone && value === "1" ? cores[k]! : value);
      k = next;
    }
    out.push(said.join(" ") + tail);
    i = end + 1;
  }
  return out.join("");
}

function three(n: number): string[] {
  const h = Math.floor(n / 100);
  const t = Math.floor((n % 100) / 10);
  const o = n % 10;
  return [...(h ? [...(h > 1 ? [ONES[h]!] : []), "yüz"] : []), ...(t ? [TENS_W[t]!] : []), ...(o ? [ONES[o]!] : [])];
}

/** A whole number spelled in Turkish ("bin", not "bir bin"); digit by digit past a billion. */
export function intToWords(n: number): string {
  if (n === 0) return "sıfır";
  if (!Number.isSafeInteger(n) || n < 0 || n >= 1e12) return String(n).split("").map((d) => (d === "0" ? "sıfır" : ONES[Number(d)])).join(" ");
  const names = ["", "bin", "milyon", "milyar"];
  const out: string[] = [];
  for (let scale = 0; n > 0; scale++) {
    const g = n % 1000;
    n = Math.floor(n / 1000);
    if (!g) continue;
    out.unshift(...(scale === 1 && g === 1 ? [] : three(g)), ...(scale ? [names[scale]!] : []));
  }
  return out.join(" ");
}

function digitString(d: string): string {
  const zeros = d.length - d.replace(/^0+/, "").length;
  const rest = d.slice(zeros);
  return [...Array(zeros).fill("sıfır"), ...(rest ? [intToWords(Number(rest))] : [])].join(" ");
}

/** `text` with whole and decimal-comma numbers spelled out; digits glued to letters ("3'ten", "B12") stay. */
export function digitsToWords(text: string): string {
  // No lookbehind (Safari before 16.4 cannot parse one): the character before the number is checked here.
  return text.replace(/(\d+)(?:,(\d+))?(?![\p{L}\p{N}'’]|,\d)/gu, (all: string, whole: string, frac: string | undefined, at: number, src: string) =>
    at > 0 && /[\p{L}\p{N},'’]/u.test(src[at - 1] ?? "") ? all : frac ? `${digitString(whole)} virgül ${digitString(frac)}` : digitString(whole),
  );
}

/** One form for comparing: lower case, punctuation dropped, numbers in digits, a lone "1" read as "bir". */
export function canonicalNumbers(text: string): string {
  return lower(wordsToDigits(text))
    .replace(/[.;:!?…"'()]/gu, " ")
    .replace(/,(?!\d)/g, " ")
    .split(/\s+/)
    .filter(Boolean)
    .map((w) => (w === "1" ? "bir" : w))
    .join(" ");
}

/**
 * A 0–10 answer without the scale said back: "sıfır ile on arasında yedi", "on üzerinden yedi", "10'da 7"
 * are 7, not 0 or 10 (the first number in the words was the scale's own end).
 */
export function dropScaleEcho(text: string): string {
  return wordsToDigits(text)
    .replace(/\b0\s*(?:ile|ila|-|–)\s*10\s*(?:arasında|arası|arasi)?/giu, " ")
    .replace(/(^|\D)10\s*(?:'?\s*(?:üzerinden|uzerinden|üstünden|ustunden)|'?\s*da|'?\s*dan)(?=\s|$)/giu, "$1 ")
    .replace(/\s+/g, " ")
    .trim();
}
