// Finds skills for a request written in someone's own words.
//
// Four signals are added up: words in common (BM25), meaning in common (vectors), what
// people usually need in the situation described, and how well vouched for a skill is.

import { dot } from "./embed.js";
import { FILLER, purpose, Speller, stem, tokens } from "./text.js";

// Words in a maker's name that do not point at one product.
const PLAIN = new Set(
  ("ai the and for with lab labs inc org team dev devs core main app apps code coding claude anthropic anthropics skill " +
    "skills plugin plugins agent agents agentic mcp tool tools toolkit kit sdk cli api open source community official " +
    "web data cloud design studio system systems software group company project projects awesome market marketplace " +
    "docs examples samples hub base work works knowledge financial services legal healthcare game games music video " +
    "marketing product growth security test testing engineering science scientific research react python java rust " +
    "development developer developers assistant workflow workflows platform prompt context memory trigger triggers english saas md com").split(" "),
);

// Always taken as names, however people write them.
const LANGUAGES = "react python java javascript typescript rust golang cpp csharp php ruby kotlin swift sql".split(" ");

// Skills for breaking into things. Someone with a spreadsheet problem wants none of them.
const ATTACK = /\b(pentest\w*|penetration test\w*|exploitation|(?<!non-)red.?team\w*|offensive|offsec|attack (methodology|techniques?|chains?|paths?|vectors?)|hack-\w+|ctf|bug.?(bounty|hunter))\b/i;
const SECURITY = /\b(secur\w*|vulnerab\w*|malware|owasp|attack\w*|exploit\w*|hack\w*)\b/;

// A skill for Swiss tax returns helps few who ask about tax returns. Whoever means it says so.
const PLACES = new Map(
  (
    "swiss switzerland|german germany deutsch|austrian austria|french france|belgian belgium|dutch netherlands|italian italy|spanish spain|" +
    "portuguese portugal|brazilian brazil brasil|mexican mexico|argentine argentina|colombian colombia|chilean chile|peruvian peru|" +
    "indian india|chinese china mandarin cn prc|taiwanese taiwan|japanese japan|korean korea|vietnamese vietnam|thai thailand|" +
    "indonesian indonesia|malaysian malaysia|singaporean singapore|filipino philippine philippines|pakistani pakistan|bangladeshi bangladesh|" +
    "australian australia|zealand|canadian canada|irish ireland|scottish scotland|poland|czech czechia|slovak slovakia|" +
    "hungarian hungary|romanian romania|bulgarian bulgaria|greek greece|serbian serbia|croatian croatia|slovenian slovenia|ukrainian ukraine|" +
    "russian russia|turkish turkey turkiye|israeli israel hebrew|arabic arab|saudi|emirati uae dubai|egyptian egypt|nigerian nigeria|" +
    "kenyan kenya|african africa|swedish sweden|norwegian norway|danish denmark|finnish finland|estonian estonia|latvian latvia|" +
    "lithuanian lithuania|icelandic iceland|albania|algeria|andorra|angola|armenia|azerbaijan|bahamas|bahrain|barbados|belarus|belize|benin|" +
    "bhutan|bolivia|bosnia|botswana|brunei|burkina|burundi|cambodia|cameroon|congo|cuba|cyprus|djibouti|dominica|dominican|ecuador|eritrea|" +
    "eswatini|ethiopia|fiji|gabon|gambia|ghana|grenada|guatemala|guinea|guyana|haiti|honduras|iran|iraq|jamaica|kazakhstan|kosovo|kuwait|" +
    "kyrgyzstan|laos|lebanon|lesotho|liberia|libya|liechtenstein|luxembourg|macedonia|madagascar|malawi|maldives|mali|malta|mauritania|" +
    "mauritius|moldova|mongolia|montenegro|morocco|mozambique|myanmar|namibia|nepal|nicaragua|niger|oman|palestine|panama|paraguay|" +
    "qatar|rwanda|samoa|senegal|seychelles|somalia|sudan|suriname|syria|tajikistan|tanzania|togo|tonga|trinidad|tunisia|turkmenistan|uganda|" +
    "uruguay|uzbekistan|vanuatu|venezuela|yemen|zambia|zimbabwe"
  ).split("|").flatMap((names) => names.split(" ").map((name) => [name, names.split(" ")[0]])),
);

// The little words of a language show which one a description is written in.
const ENGLISH = /\b(the|and|for|with|when|from|this|that|your|use|of|to|or)\b/gi;
const WRITTEN_IN = {
  french: /\b(le|la|les|des|une|avec|pour|dans|sur|est|ou|quand|et|du|de)\b/gi,
  portuguese: /\b(para|com|uma|quando|em|dos|das|ou|que|usar|do|da)\b/gi,
  spanish: /\b(para|con|una|cuando|en|los|las|que|usar|del|el|y)\b/gi,
  german: /\b(und|der|die|das|mit|ein|eine|oder|wenn|bei|von|zur|zum)\b/gi,
  italian: /\b(per|con|una|quando|di|della|che|il|gli|e)\b/gi,
  turkish: /\b(ve|ile|bir|veya)\b|\biçin\b/gi,
  indonesian: /\b(dan|untuk|dari|yang|dengan|atau|saat)\b/gi,
  vietnamese: /\b(khi|cho|theo|trong)\b|\b(và|của|các)(?=\s)/gi,
};

// Other scripts need no words. These descriptions often go on in English, for the agent.
const OTHER = /[\u0400-\u0e7f\u3040-\ud7af]/g;
const SCRIPTS = { japanese: /[\u3040-\u30ff]/, korean: /[\uac00-\ud7af]/, chinese: /[\u4e00-\u9fff]/, russian: /[\u0400-\u04ff]/, arabic: /[\u0600-\u06ff]/, thai: /[\u0e00-\u0e7f]/, hebrew: /[\u0590-\u05ff]/ };

const K1 = 1.2;
const B = 0.5;
const NAME_WEIGHT = 3;

// Set against tests/queries.json and requests like them. The best values form a flat top, so
// these are round numbers on it.
//
// "prior" is what a skill's record is worth: who made it, does it work, is it used. It counts
// "steep", squared, so that a strong record on all three can overrule a slightly closer match
// and a badge alone can't. Fit above "plenty" counts for less ("beyond"): once skills clearly
// do the job, the one with the better record should win. A "broad" request ("web dev") fits
// hundreds of skills about equally, so the record counts a little more there.
export const WEIGHTS = {
  words: 0.3, meaning: 1, needWords: 0.3, needMeaning: 0.8, lean: 0.2, named: 0.15,
  prior: 0.7, steep: 2, broad: 1.25, plenty: 1.2, beyond: 0.7,
  tied: 0.25, topic: 0.2, attack: 0.3, later: 0.04, astray: 0.6,
};

// A request is taken to describe a known situation from this likeness upwards.
export const SURE = 0.6;

// Long requests tell a story around what is wrong, so their parts are read one by one as well.
// A part alone can mislead: how much of it counts is `part`, the rest is up to the whole.
export const LONG = { words: 12, parts: 5, part: 0.4 };
const BREAKS = /[,.;:!?()\n]+|\b(?:and|but|so|because|then|or|while|when|that|which|who)\b/i;

const WORTH_SHOWING = 0.2;

// A word held by more skills than this is a subject. Fewer, and it may be someone's name for something.
const RARE = 25;

// Vectors are kept as bytes. As STEP in src/skill_receipts/embed.py.
export const STEP = 0.45 / 127;

// The model gives texts that share nothing a likeness of about 0.2, and hardly any pair more than 0.7.
const scaled = (likeness) => Math.max(0, (likeness - 0.2) / 0.5);

/** The language of a description, or null if it is English. */
function writtenIn(text) {
  const count = (pattern, part = text) => part.match(pattern)?.length ?? 0;
  if (count(OTHER, text.slice(0, 60)) > 4 || count(OTHER) > text.length / 5) return Object.keys(SCRIPTS).find((name) => SCRIPTS[name].test(text)) ?? null;
  const english = count(ENGLISH);
  if (english > 5) return null;
  const [name, most] = Object.entries(WRITTEN_IN).map(([language, words]) => [language, count(words)]).sort((a, b) => b[1] - a[1])[0];
  return most >= 3 && most > english ? name : null;
}

/** How well a skill serves the best of several needs. */
const served = (needs, id) =>
  needs.reduce((most, aim) => Math.max(most, WEIGHTS.needWords * (aim.words.get(id) ?? 0) + WEIGHTS.needMeaning * aim.meaning[id] - aim.lost), 0);

export class Finder {
  /**
   * @param {{slug: string, name: string, about: string, publisher: string, repo: string, prior: number}[]} skills
   * @param {{id: string, means: string, says: string[], find: string[], or?: string, broad?: boolean}[]} situations
   *   What people say, and the kinds of help (`find`) that would do, the likeliest first.
   * @param {string[]} names words the catalog writes with a capital: Godot, Postgres, SEO.
   *   A request that names one is mostly about that one.
   */
  constructor(skills, situations, names = []) {
    this.skills = skills;
    this.situations = situations;
    const plain = (word) => FILLER.has(word) || PLAIN.has(word) || PLACES.has(word);
    this.names = new Set([...names.flatMap(tokens).filter((w) => !plain(w)), ...LANGUAGES]);
    // Abbreviations such as SEO and LLMs are subjects. Godot and Vitest are one product each.
    this.products = new Set(names.filter((name) => /[a-z]/.test(name.replace(/s$|\.\w+$/, ""))).flatMap(tokens).filter((w) => !plain(w)));
    this.#index();
    this.#tie();
    for (const situation of situations) {
      for (const word of tokens([...situation.says, ...situation.find].join(" "))) this.#count(word, 3);
    }
    for (const word of FILLER) this.#count(word, 500);
    this.speller = new Speller(this.counts, () => false);
  }

  /**
   * Reads every skill once. Words and stems are numbered, because the catalog has a
   * million words but few different ones, and arrays are much quicker than maps.
   */
  #index() {
    const words = new Map(); // word -> number
    const counts = []; // word number -> occurrences
    const stemOf = []; // word number -> stem number
    const stems = new Map(); // stem -> number
    const holders = []; // stem number -> [skill, weight, skill, weight, ...]
    const weights = []; // stem number -> its weight in the skill being read
    const lengths = [];

    this.attacks = this.skills.map((skill) => ATTACK.test(`${skill.repo} ${skill.slug} ${skill.about.slice(0, 120)}`));
    this.skills.forEach((skill, id) => {
      const touched = [];
      const add = (text, weight) => {
        const found = tokens(text);
        for (const word of found) {
          let n = words.get(word);
          if (n === undefined) {
            words.set(word, (n = words.size));
            counts.push(0);
            const key = stem(word);
            if (!stems.has(key)) {
              stems.set(key, stems.size);
              holders.push([]);
              weights.push(0);
            }
            stemOf.push(stems.get(key));
          }
          counts[n]++;
          const at = stemOf[n];
          if (!weights[at]) touched.push(at);
          weights[at] += weight;
        }
        return found.length;
      };
      lengths.push(add(purpose(skill.about), 1));
      // A name says the same thing twice (slug and title), so the longer spelling is enough.
      add(skill.slug, NAME_WEIGHT);
      add(`${skill.publisher} ${skill.repo.split("/")[1]}`, 1);
      for (const at of touched) {
        holders[at].push(id, weights[at]);
        weights[at] = 0;
      }
    });

    this.counts = new Map([...words].map(([word, n]) => [word, counts[n]]));
    this.postings = new Map([...stems].map(([key, n]) => [key, holders[n]]));
    const average = lengths.reduce((a, b) => a + b, 0) / (lengths.length || 1);
    this.norms = lengths.map((length) => K1 * (1 - B + (B * length) / average));
  }

  /**
   * Notes what each skill is tied to: a product such as Twilio, a country, a language.
   * Someone who asks for call notes without naming Twilio is probably not after a Twilio skill.
   */
  #tie() {
    const makers = new Map(); // maker -> [number of skills, words that are its names, words that may be]
    const makerOf = (skill) => `${skill.publisher} ${skill.repo}`;
    for (const skill of this.skills) {
      const maker = makerOf(skill);
      if (makers.has(maker)) makers.get(maker)[0]++;
      else makers.set(maker, [1, new Set(tokens(maker).filter((w) => w.length > 2 && !/^\d+$/.test(w) && !PLAIN.has(w)))]);
    }
    for (const maker of makers.values()) {
      const [count, names] = maker;
      maker.push([...names].filter((name) => !this.products.has(name) && this.#spread(name) - count > RARE));
      for (const name of maker[2]) names.delete(name);
    }
    // "Power" in "a new Power Apps app" is a name. In "power users" it is not.
    const written = (word, about) => new RegExp(`[a-z,;)"] ${word[0].toUpperCase()}${word.slice(1)}\\b`).test(about);
    this.ties = this.skills.map((skill) => {
      const slug = tokens(skill.slug);
      const start = [...slug, ...tokens(skill.about.slice(0, 260))];
      const ties = new Set(slug.filter((w) => this.products.has(w)));
      const [, names, maybe] = makers.get(makerOf(skill));
      for (const name of maybe) if (written(name, skill.about)) ties.add(name);
      // One product right at the start is what the skill is for. Several are examples, and
      // nearly everyone is on GitHub. The very first word has a capital in any case.
      const opening = new Set(tokens(purpose(skill.about)).slice(1, 9).filter((w) => this.products.has(w) && !new RegExp(`\\b${w}\\b`).test(skill.about)));
      if (opening.size === 1 && !opening.has("github")) ties.add([...opening][0]);
      start.forEach((word, n) => {
        if (names.has(word)) ties.add(word);
        if (n < slug.length + 16 && PLACES.has(word)) ties.add(PLACES.get(word));
      });
      const language = writtenIn(skill.about);
      if (language) ties.add(language);
      return [...ties];
    });
  }

  /**
   * Adds made-up names, which takes a dictionary to recognize. "Kurtosis" is somebody's
   * name for something. "Songwriting" is two words in one.
   * @param {(word: string) => boolean} isWord
   */
  #tieCoined(isWord) {
    const joined = (w) => Array.from({ length: Math.max(0, w.length - 5) }, (_, n) => n + 3).some((at) => isWord(w.slice(0, at)) && isWord(w.slice(at)));
    const coined = (w, about) =>
      w.length > 1 && !/^\d+$/.test(w) && !isWord(w) && this.#spread(w) <= 5 &&
      (!joined(w) || new RegExp(`[a-z,;)] ${w[0].toUpperCase()}${w.slice(1)}\\b`).test(about));
    this.skills.forEach((skill, id) => {
      for (const word of tokens(skill.slug)) if (!this.ties[id].includes(word) && coined(word, skill.about)) this.ties[id].push(word);
    });
  }

  /** How many skills hold a word. */
  #spread(word) {
    return (this.postings.get(stem(word))?.length ?? 0) / 2;
  }

  #count(word, by) {
    this.counts.set(word, (this.counts.get(word) ?? 0) + by);
  }

  /**
   * Adds understanding of meaning once the model has been downloaded.
   * @param {import("./embed.js").Encoder} encoder
   * @param {Int8Array} vectors one for each skill
   * @param {Int8Array} phrases one for everything people say and may need, in the order of the situations
   */
  attach(encoder, vectors, phrases) {
    this.encoder = encoder;
    this.vectors = vectors;
    this.speller = new Speller(this.counts, (word) => encoder.knows(word));
    this.#tieCoined((word) => encoder.knows(word) || encoder.knows(stem(word)));
    let at = 0;
    const next = () => Float32Array.from(phrases.subarray(at, (at += encoder.dims)), (x) => x * STEP);
    this.phrases = [];
    this.aims = new Map();
    for (const situation of this.situations) {
      for (const _ of situation.says) this.phrases.push({ situation, vector: next() });
      this.aims.set(situation, situation.find.map(next));
    }
  }

  idf(key) {
    const rows = this.postings.get(key);
    const count = rows ? rows.length / 2 : 0;
    return Math.log(1 + (this.skills.length - count + 0.5) / (count + 0.5));
  }

  #content(words) {
    return [...new Set(this.#meaningful(words).map(stem))];
  }

  /** Drops filler. "Skill" is filler in "a skill for resumes" but not in "write my own skills". */
  #meaningful(words) {
    const about = /\b(write|writing|create|creating|build|building|make|making|improve|test|package|publish|share|author|own)\b(?: \w+){0,3} (skills?|plugins?)\b(?! (for|to|that|which|about|on|with|in|when)\b)/.test(words.join(" "));
    return words.filter((w) => !FILLER.has(w) || (about && /^skills?$/.test(w)));
  }

  /** Corrects spelling and splits a request into its meaningful parts. */
  read(text) {
    const typed = tokens(text);
    const words = this.speller.fix(typed);
    return { typed, words, text: words.join(" "), stems: this.#content(words), changed: words.join(" ") !== typed.join(" ") };
  }

  /** The parts of a long request that say something by themselves. */
  #parts(text, request) {
    if (request.words.length < LONG.words) return [];
    const parts = text.split(BREAKS).map((part) => this.read(part)).filter((part) => part.words.length > 2 && part.stems.length > 1);
    return parts.length > 1 ? parts.sort((a, b) => b.stems.length - a.stems.length).slice(0, LONG.parts) : [];
  }

  /** The known situations that sound most like the request, best first. */
  #situationsLike(vector, parts) {
    const compare = (heard, best) => {
      for (const { situation, vector } of this.phrases) {
        const likeness = dot(heard, vector);
        if (likeness > (best.get(situation) ?? 0)) best.set(situation, likeness);
      }
      return best;
    };
    const best = compare(vector, new Map());
    const inPart = new Map();
    for (const part of parts) compare(this.encoder.question(part.text), inPart);
    for (const [situation, likeness] of inPart) {
      const whole = best.get(situation) ?? 0;
      if (likeness > whole) best.set(situation, whole + (likeness - whole) * LONG.part);
    }
    return [...best].map(([situation, likeness]) => ({ situation, likeness })).sort((a, b) => b.likeness - a.likeness);
  }

  #holders(key) {
    return (this.postings.get(key) ?? []).filter((_, n) => n % 2 === 0);
  }

  /** BM25, scaled so that 1 means every word of the request is well matched. */
  #wordScores(keys) {
    const scores = new Map();
    let possible = 0;
    for (const key of keys) {
      const idf = this.idf(key);
      possible += idf * (K1 + 1);
      const rows = this.postings.get(key);
      if (!rows) continue;
      for (let n = 0; n < rows.length; n += 2) {
        const [id, weight] = [rows[n], rows[n + 1]];
        scores.set(id, (scores.get(id) ?? 0) + (idf * weight * (K1 + 1)) / (weight + this.norms[id]));
      }
    }
    if (possible) for (const [id, score] of scores) scores.set(id, score / possible);
    return scores;
  }

  /** How close every skill is in meaning, from 0 to a little over 1. */
  #meaningScores(vector) {
    const dims = vector.length;
    const out = new Float32Array(this.skills.length);
    for (let id = 0, at = 0; id < out.length; id++) {
      let sum = 0;
      for (let d = 0; d < dims; d++, at++) sum += this.vectors[at] * vector[d];
      out[id] = scaled(sum * STEP);
    }
    return out;
  }

  /** The separate signals for every skill, before they are weighed. */
  signals(text, need) {
    const request = this.read(text);
    const out = { request, words: this.#wordScores(request.stems), known: [], situation: null, likeness: 0, trust: 0 };
    out.hostile = ATTACK.test(request.text) || SECURITY.test(request.text);
    out.named = [...new Set(request.words.filter((w) => this.names.has(w)))].map((w) => new Set(this.#holders(stem(w))));
    if (!this.encoder || !request.words.length) return out;

    const vector = this.encoder.question(request.text);
    out.meaning = this.#meaningScores(vector);
    out.known = this.#situationsLike(vector, this.#parts(text, request));
    const top = need ? { situation: this.situations.find((s) => s.id === need), likeness: 1 } : out.known[0];
    out.likeness = top?.likeness ?? 0;
    if (out.likeness < SURE) return out;
    out.situation = top.situation;
    out.hostile ||= top.situation.cat === "security";
    // How far to rely on the situation instead of the literal words.
    out.trust = Math.min(1, 0.4 + (out.likeness - SURE) / 0.3);
    out.needs = this.#needsOf(top.situation, vector);
    return out;
  }

  /** What would help in a situation. Of several needs, the one closest to the request counts most. */
  #needsOf(situation, vector) {
    const aims = this.aims.get(situation);
    const closeness = aims.map((aim) => scaled(dot(vector, aim)));
    const closest = Math.max(...closeness);
    return aims.map((aim, n) => ({
      words: this.#wordScores(this.#content(tokens(situation.find[n]))),
      meaning: this.#meaningScores(aim),
      lost: (n && WEIGHTS.later) + (closest - closeness[n]) * Math.min(1, closest) * WEIGHTS.astray,
    }));
  }

  /** How well one skill fits, from 0 to a little under 2. */
  fit(id, signals) {
    const { meaning, trust } = signals;
    const w = signals.words.get(id) ?? 0;
    let own = meaning ? WEIGHTS.words * w + WEIGHTS.meaning * meaning[id] : w;
    if (trust) {
      own = own * (1 - WEIGHTS.lean * trust) + served(signals.needs, id) * trust;
      // "Core loop" means one thing in games and another in marketing.
      if (!this.skills[id].topics.includes(signals.situation.cat)) own -= WEIGHTS.topic * trust;
    }
    if (signals.named.length) {
      const held = signals.named.filter((holders) => holders.has(id)).length;
      own += WEIGHTS.named * ((2 * held) / signals.named.length - 1);
    }
    if (this.attacks[id] && !signals.hostile) own -= WEIGHTS.attack;
    return own;
  }

  /** The share of what a skill is tied to that nobody asked for. */
  #unasked(id, said) {
    const ties = this.ties[id];
    return ties.length && ties.filter((name) => !said.has(name)).length / ties.length;
  }

  /**
   * @param {string} text the request
   * @param {{keep?: (skill: object) => boolean, limit?: number, need?: string}} options
   *   `need` forces a situation by id; `keep` filters the results.
   */
  search(text, { keep, limit = 20, need } = {}) {
    const signals = this.signals(text, need);
    // Someone with a spreadsheet problem need not say "Excel" to mean it.
    const meant = signals.situation ? tokens(signals.situation.find.join(" ")) : [];
    const said = new Set([...signals.request.words, ...meant].flatMap((word) => [word, PLACES.get(word) ?? word]));
    // Hundreds of skills fit "web dev" about equally. Then being well known and proven decides.
    const lead = WEIGHTS.prior * (signals.situation?.broad && !signals.named.length ? WEIGHTS.broad : 1);
    const rows = [];
    for (let id = 0; id < this.skills.length; id++) {
      const skill = this.skills[id];
      if (keep && !keep(skill)) continue;
      const close = this.fit(id, signals);
      const tied = WEIGHTS.tied * this.#unasked(id, said);
      const fit = close - tied;
      if (fit < WORTH_SHOWING) continue;
      // Once a skill clearly fits, who vouches for it matters more than being a little closer still.
      const enough = Math.min(close, WEIGHTS.plenty + (close - WEIGHTS.plenty) * WEIGHTS.beyond);
      rows.push({ skill, id, fit, score: enough - tied + lead * skill.prior ** WEIGHTS.steep * Math.min(1, fit) });
    }
    rows.sort((a, b) => b.score - a.score);
    const { request, situation, likeness, known, trust, meaning } = signals;
    return { request, situation, likeness, known, trust, byMeaning: Boolean(meaning), rows: rows.slice(0, limit), total: rows.length };
  }
}
