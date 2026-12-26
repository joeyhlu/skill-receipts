// Words, stems and spelling. Used the same way on skills and on questions.

const SITES = new Set(["tiktok", "youtube", "facebook", "github", "linkedin"]);
const SPELLED = [
  [/\bc\+\+/g, "cpp"], [/\bc#/g, "csharp"], [/\bf#/g, "fsharp"], [/\.net\b/g, " dotnet"],
  [/\b(next|node|vue|nuxt|three|express|react|d3|p5|chart|electron|ember)\.js\b/g, "$1js"],
  [/\b(tik|you|face|git|linked) (tok|tube|book|hub|in)\b/g, (whole, a, b) => (SITES.has(a + b) ? a + b : whole)],
  [/\bk8s\b/g, "kubernetes"], [/\bpostgre(s?sql|ss|)\b/g, "postgres"], [/\ba11y\b/g, "accessibility"],
  [/\bgo (code|programs?|tests?|modules?|services?|routines?|developer)\b/g, "golang $1"], [/\b(cod(?:e|ing)|program(?:ming)?|written|app|api|server|backend|service) in go\b/g, "$1 in golang"],
  [/\bi18n\b/g, "internationalization"], [/\bl10n\b/g, "localization"], [/\bjs\b/g, "javascript"], [/\bts\b/g, "typescript"],
  [/['’]/g, ""],
];

// Nearly all text has none of the spellings above, and one test is far cheaper than all of them.
const SPECIAL = /[+#'’]|\.net|\.js|\b(tik|you|face|git|linked) |k8s|postgre|a11y|i18n|l10n|\bjs\b|\bts\b|\bgo\b/;

export function tokens(text) {
  let clean = text.toLowerCase();
  if (/[^\0-\x7f]/.test(clean)) clean = clean.normalize("NFD").replace(/\p{Mn}/gu, "");
  if (SPECIAL.test(clean)) for (const [from, to] of SPELLED) clean = clean.replace(from, to);
  return clean.match(/[a-z0-9]+/g) ?? [];
}

const EXCLUSION =
  /\b(?:(?:do not|don['’]t|does not|never|not) (?:use|trigger|for|intended|apply|activate|invoke|meant|suitable|load)|skip (?:when|for|if|this)|skip:)(?:[^.;)]|\.(?!\s|$))*/gi;

/**
 * Descriptions often say what a skill is not for: "NOT for puzzle games". Those words
 * would match the very requests the author sends elsewhere. Same as purpose() in build.py.
 */
export const purpose = (text) => text.replace(EXCLUSION, " ");

// Words that carry no meaning in a request. "Skill" and "Claude" are in nearly every
// entry, so they say nothing either.
export const FILLER = new Set(
  ("a an the i im ive id me my mine we our us you your it its they them their he she his her this that these those " +
    "is am are was were be been being do does did done doing have has had having can could will would shall should " +
    "may might must and or but if so as at by for from in into of off on onto out over to up with about than then " +
    "too very just really pretty quite some any all every each no not dont doesnt isnt arent wasnt wont cant didnt " +
    "there here what which who whom whose when where why how need needs want wants wanna gonna like likes help helps " +
    "helping please pls plz thanks thank hi hello hey ok okay get gets got getting give gives make makes making made " +
    "use uses using used find finds something someone thing things stuff way kind sort lot lots more most good best " +
    "better nice great new also only own same such let lets go going goes know think feel feels seem seems look looks " +
    "looking try trying keep keeps skill skills claude etc because cause while since again always never ever one two " +
    "im u ur r n idk tbh rn being").split(/\s+/),
);

// Without the s these are other words: new, Canva, a window.
const stems = new Map(["news", "canvas", "windows"].map((word) => [word, word]));

/** A rough stem: enough for "debugging" to meet "debug" and "websites" to meet "website". */
export function stem(word) {
  let out = stems.get(word);
  if (out === undefined) stems.set(word, (out = cut(word)));
  return out;
}

function cut(word) {
  if (word.length < 4 || /\d/.test(word)) return word;
  let w = word;
  if (w.endsWith("ies") && w.length > 4) w = w.slice(0, -3) + "y";
  else if (/[^su]s$/.test(w) && !w.endsWith("is")) w = w.slice(0, -1);
  if (/(is|iz)ations?$/.test(w)) w = w.replace(/ations?$/, "");
  if (w.length > 7) w = w.replace(/[ai]ble$/, "");
  const bare = w.replace(/(ing|ed)$/, "");
  if (bare !== w && bare.length >= 3 && /[aeiouy]/.test(bare)) {
    w = /([bdfgmnprt])\1$/.test(bare) ? bare.slice(0, -1) : bare;
  }
  if (w.length > 4 && w.endsWith("e")) w = w.slice(0, -1);
  return w.replace(/is$/, "iz");
}

// Fingers swap letters ("ksill") and leave them out ("lawer") more often than they add or mistake one.
const SWAPPED = 0.75;
const LEFT_OUT = 0.65;

/** How many typing slips lie between a word as typed and the word meant; stops early above `limit`. */
export function slips(typed, meant, limit) {
  if (Math.abs(typed.length - meant.length) > limit) return limit + 1;
  let before = [];
  let last = Array.from({ length: meant.length + 1 }, (_, n) => n * LEFT_OUT);
  for (let i = 1; i <= typed.length; i++) {
    const row = [i];
    let least = i;
    for (let j = 1; j <= meant.length; j++) {
      const same = typed[i - 1] === meant[j - 1];
      let cost = Math.min(last[j] + 1, row[j - 1] + LEFT_OUT, last[j - 1] + (same ? 0 : 1));
      if (i > 1 && j > 1 && typed[i - 1] === meant[j - 2] && typed[i - 2] === meant[j - 1]) cost = Math.min(cost, before[j - 2] + SWAPPED);
      row.push(cost);
      if (cost < least) least = cost;
    }
    if (least > limit) return limit + 1;
    before = last;
    last = row;
  }
  return last[meant.length];
}

/** Repairs typing slips, using the words of the catalog and an English dictionary. */
export class Speller {
  /**
   * @param {Map<string, number>} counts how often each word occurs in the catalog
   * @param {(word: string) => boolean} isWord true for ordinary English words
   */
  constructor(counts, isWord) {
    this.counts = counts;
    this.isWord = isWord;
    this.byLength = new Map();
    for (const [word, count] of counts) {
      // Only correct towards real words: rare ones may be slips or odd project names.
      if (word.length < 2 || /\d/.test(word) || count < (isWord(word) ? 2 : 25)) continue;
      if (!this.byLength.has(word.length)) this.byLength.set(word.length, []);
      this.byLength.get(word.length).push(word);
    }
    this.memory = new Map();
  }

  fine(word) {
    return word.length < 3 || /\d/.test(word) || this.#real(word) || this.#built(word);
  }

  #real(word) {
    return this.isWord(word) || (this.counts.get(word) ?? 0) >= 3;
  }

  /** "Rerender", "unpublish", "playtesters": not in the dictionary, yet made of words that are. */
  #built(word) {
    if (word.length < 6) return this.#real(word.replace(/s$/, ""));
    const start = word.match(/^(re|un|de|pre|non|sub|auto|multi|over|under|co|anti|micro|super)(?=\w{5})/)?.[0] ?? "";
    const rest = word.slice(start.length);
    return ["", "s", "es", "ers", "er", "ing", "ed", "ly", "able", "less"].some(
      (end) => rest.endsWith(end) && (start || end) && rest.length - end.length >= 4 &&
        (this.#real(rest.slice(0, rest.length - end.length)) || this.#real(rest.slice(0, rest.length - end.length) + "e")),
    );
  }

  fix(words) {
    const out = [];
    for (let n = 0; n < words.length; n++) {
      const word = words[n];
      const next = words[n + 1];
      // "skil lfor": the space landed one letter off, so at least one half is no word.
      const moved = next && (!this.fine(word) || !this.fine(next)) && this.#respace(word + next, word.length);
      if (moved) {
        out.push(...moved);
        n++;
      } else {
        out.push(this.fine(word) ? word : (this.nearest(word) ?? word));
      }
    }
    return out;
  }

  #respace(run, gap) {
    if (/\d/.test(run)) return null;
    for (const at of [gap + 1, gap - 1]) {
      const pair = [run.slice(0, at), run.slice(at)];
      if (pair.every((w) => w.length > 1 && (FILLER.has(w) || (this.fine(w) && w.length > 2)))) return pair;
    }
    return null;
  }

  // Three letters leave little to go on: "teh" and "ned" are safe to fix, "tik" is not.
  #shortFiller(word) {
    const near = [...FILLER].filter((other) => other.length > 2 && other[0] === word[0] && slips(word, other, 1) <= 1);
    return near.sort((a, b) => (this.counts.get(b) ?? 0) - (this.counts.get(a) ?? 0) || a.length - b.length)[0] ?? null;
  }

  nearest(word) {
    if (this.memory.has(word)) return this.memory.get(word);
    if (word.length < 4) return this.#shortFiller(word);
    // Two slips in a short word leave too little of it: "juggle" would become "judge".
    const limit = word.length < 7 ? 1 : 2;
    let best = null;
    let lowest = Infinity;
    for (let length = word.length - 2; length <= word.length + 2; length++) {
      for (const other of this.byLength.get(length) ?? []) {
        let distance = slips(word, other, limit);
        if (distance > limit) continue;
        // People rarely get the first letter wrong or add two at the end ("klingon" is not
        // "kling"), and common words are likelier meant.
        const start = word[0] === other[0] || (word[0] === other[1] && word[1] === other[0]);
        if (distance > 1 && (!start || word.startsWith(other))) continue;
        distance += start ? 0 : 0.6;
        const cost = distance - Math.log10(this.counts.get(other)) * 0.18;
        if (cost < lowest) [lowest, best] = [cost, other];
      }
    }
    this.memory.set(word, best);
    return best;
  }
}
