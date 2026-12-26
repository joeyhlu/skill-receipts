// The conversation: works out what someone means and answers with a skill and its proof.
// Returns plain data. app.js turns it into page elements, so nothing here touches the page.

import { tokens } from "./text.js";

export const VERIFIED = new Set(["anthropic", "official", "maker"]);

// Below this, an answer comes with a warning. Requests that no skill can help with ("order a
// pizza") mostly score lower, fair ones higher. A known situation lifts the fit of everything
// near it, so there the bar is higher, and words alone score lower than words and meaning.
const enough = ({ byMeaning, trust }) => (byMeaning ? 0.65 + 0.3 * trust : 0.4);

// From here on a skill fits, even if others come closer.
const CLEAR = 1.1;

// Below this likeness to a known situation, the closest one is right about half the time, but
// one of the closest four is in three cases out of four. So the others are offered as well.
const CLOSE = 0.7;

const FILTERS = {
  verified: { say: "verified makers only", keep: (s) => VERIFIED.has(s.tier) },
  anthropic: { say: "made by Anthropic only", keep: (s) => s.tier === "anthropic" },
  tested: { say: "only skills with test results", keep: (s) => s.with !== null && s.with > s.without },
  popular: { say: "widely used only", keep: (s) => (s.installs ?? 0) >= 1000 || s.stars >= 1000 },
};

// Checked in order. Those marked `after` only make sense once there is a pick to talk about.
const INTENTS = [
  ["thanks", /^(ok |okay |great |cool |nice |perfect |awesome )*(thanks?|thank you|thx|ty|cheers|perfect|awesome)\b[\w ]{0,20}$/],
  ["hello", /^(hi+|hey+|hello|yo|sup|good (morning|evening|afternoon))( there| claude)?$/],
  ["about", /\b(what|which) (can|do) you (do|know)|how (do|does) (you|this|it) work\b(?! with)|who (made|are) (you|this)|^help$|what is this( site| app)?$/],
  ["what-skill", /\bwhat(s| is| are)( a| an)?( claude| agent)? skills?$/],
  ["what-verified", /\bwhat (does|is|do you mean by) ("|')?(verified|official|screened|grade|tested|proof|receipts?)\b/],
  ["compare", /\b(compare|difference|versus|vs|which (one )?is better|better one)\b/, "after"],
  ["install", /\b(install|set ?up|download|add) (it|this|that|the (first|second|third|top)( one)?)\b|^(install|download|how (do|can|to) (i |you )?(install|use|get|add|run)( it| this| that)?)$|\bhow (do|can) i (install|use|get|add) (it|this|that)\b/, "after"],
  ["safe", /\b(safe|safety|trust|trustworthy|legit|virus|malware|dangerous|secure to use|risky?)\b(?=.{0,12}$)/, "after"],
  ["proof", /\b(proof|prove|evidence|receipts?|results?|impact|really work|does (it|this|that) (actually |really )?(work|help)|is (it|this) (any )?good|how good|before and after)\b(?=.{0,16}$)|^(why|why (this|that)( one)?|show me)$/, "after"],
  ["more", /^(no|nope|nah|not (this|that|it|these)( one)?|(show |give |see )?(me )?(some |any )?(an)?others?( one| ones| skills?| options?)?|(show |give )?(me )?more( options?| skills?)?|next( one)?|something else|anything else|(a )?different( one)?|try again|what else)( please)?$/, "after"],
];

const ONLY = [
  ["anthropic", /\b(only|just)\b.*\banthropic\b|\banthropic\b.*\bonly\b|^(made )?by anthropic$/],
  ["verified", /\b(only|just)\b.*\b(verified|official|trusted)\b|\b(verified|official|trusted)\b.*\bonly\b|^(verified|official|trusted)( ones?| skills?| makers?)?$/],
  ["tested", /\b(only|just)\b.*\b(tested|proven|proof|evidence)\b|\b(tested|proven|with (proof|evidence|tests|test results))\b.*\bonly\b|^(tested|proven)( ones?| skills?)?$|^with (proof|evidence|test results)$/],
  ["popular", /\b(only|just)\b.*\b(popular|widely used|well known)\b|^(most )?popular( ones?| skills?)?$/],
];

const ORDINALS = [/\b(first|1st|top)( one)?\b|^(number |no |#)?1$/, /\b(second|2nd)( one)?\b|^(number |no |#)?2$/, /\b(third|3rd)( one)?\b|^(number |no |#)?3$/];

export class Chat {
  /**
   * @param {import("./search.js").Finder} finder
   * @param {(skill: object) => Promise<object>} receipt loads the full record of a skill
   */
  constructor(finder, receipt) {
    this.finder = finder;
    this.receipt = receipt;
    this.reset();
  }

  reset() {
    this.last = null; // the request being worked on: {text, need, filters, picks, seen}
    this.pick = null; // the skill "it" refers to
  }

  /** @returns {Promise<{kind: string, text: string[], picks?: object[], skill?: object, chips?: object[]}>} */
  async reply(text) {
    const raw = text.trim().slice(0, 600);
    const plain = this.finder.read(raw).text;
    if (!plain) return { kind: "note", text: ["Tell me what you are trying to do, in any words you like."], chips: starters() };

    const only = this.last && ONLY.find(([, pattern]) => pattern.test(plain));
    if (only) return this.narrow(only[0]);

    for (const [name, pattern, after] of INTENTS) {
      if (after && !this.pick) continue;
      if (!pattern.test(plain)) continue;
      this.#point(plain);
      return this[`on_${name.replace("-", "_")}`]();
    }
    if (this.last && this.#point(plain) && tokens(raw).length <= 5) return this.on_proof();
    if (this.last && isRefinement(plain)) return this.search(`${this.last.text} ${raw}`, { refined: raw });
    return this.search(raw);
  }

  /** Lets "the second one" change what "it" means. */
  #point(plain) {
    const n = ORDINALS.findIndex((pattern) => pattern.test(plain));
    const skill = n >= 0 && this.last?.picks[n]?.skill;
    if (skill) this.pick = skill;
    return Boolean(skill);
  }

  narrow(filter) {
    const { text, need } = this.last;
    return this.search(text, { need, filters: [filter] });
  }

  search(text, { need, filters = [], refined, seen = new Set() } = {}) {
    const keep = (skill) => !seen.has(skill.id) && filters.every((name) => FILTERS[name].keep(skill));
    const found = this.finder.search(text, { keep, need, limit: 60 });
    const { request, situation } = found;
    if (!request.stems.length) {
      return { kind: "note", text: ["Happy to. What should it help with?"], chips: starters() };
    }
    const picks = choose(found.rows);
    const best = picks[0];
    const strong = best && best.fit >= enough(found);

    const lines = [];
    if (refined) lines.push(`Adding “${refined}” to your last request.`);
    if (situation && !refined) lines.push(`I read this as: ${situation.means}.`);
    else if (request.changed && !refined) lines.push(`I read that as “${request.text}”.`);
    if (filters.length) lines.push(`Showing ${filters.map((name) => FILTERS[name].say).join(", ")}.`);

    const doubt = !strong || (situation && found.likeness < CLOSE);
    const chips = need ? [] : this.#otherReadings(found, doubt).map(({ id, means }) => ({ say: situation ? `No, ${means}` : means[0].toUpperCase() + means.slice(1), need: id, text }));

    if (!best) {
      this.last = { text, need, filters, picks: [], seen };
      this.pick = null;
      lines.push(filters.length ? "Nothing in the catalog fits with that limit." : "I found nothing for that. Try naming the task, the tool or the kind of file.");
      if (filters.length) chips.push({ say: "Drop the limit", need, text });
      return { kind: "note", text: lines, chips: chips.length ? chips : starters() };
    }

    this.last = { text, need, filters, picks, seen: new Set([...seen, ...picks.map((p) => p.skill.id)]) };
    this.pick = best.skill;
    if (!strong) lines.push(!chips.length ? "I am not sure about this one. The closest I have:" : situation ? "I am not sure I got that right. Did you mean something else?" : "I am not sure what you need. Is it one of these?");
    if (strong) chips.push({ say: "Does it work?" }, { say: "How do I install it?" }, { say: "Is it safe?" });
    chips.push({ say: "Show others" });
    if (!doubt && !filters.length && picks.some((p) => !VERIFIED.has(p.skill.tier))) chips.push({ say: "Verified makers only" });
    return { kind: "picks", text: lines, picks, strong, total: found.total, situation, chips };
  }

  /** What else the request could mean: the usual mix-up, what is about as likely, and in doubt the next few. */
  #otherReadings({ situation, known, likeness }, doubt) {
    const near = (gap) => known.filter((k) => k.situation !== situation && k.likeness > likeness - gap).map((k) => k.situation);
    if (doubt) return near(0.15).slice(0, 3);
    if (situation?.or) return this.finder.situations.filter((s) => s.id === situation.or);
    return near(0.05).slice(0, 1);
  }

  on_more() {
    const { text, need, filters, seen } = this.last;
    const before = [this.last, this.pick];
    const reply = this.search(text, { need, filters, seen });
    if (reply.picks) return reply;
    [this.last, this.pick] = before;
    return {
      kind: "note",
      text: ["That was everything I have for this. Say it another way and I will look again."],
      chips: filters.length ? [{ say: "Drop the limit", need, text }] : [],
    };
  }

  async on_proof() {
    return { kind: "proof", skill: this.pick, receipt: await this.receipt(this.pick), text: [], chips: [{ say: "How do I install it?" }, { say: "Is it safe?" }, { say: "Show others" }] };
  }

  async on_install() {
    return { kind: "install", skill: this.pick, receipt: await this.receipt(this.pick), text: [], chips: [{ say: "Is it safe?" }, { say: "Does it work?" }] };
  }

  async on_safe() {
    return { kind: "safe", skill: this.pick, receipt: await this.receipt(this.pick), text: [], chips: [{ say: "How do I install it?" }, { say: "Verified makers only" }] };
  }

  on_compare() {
    return { kind: "compare", picks: this.last.picks, text: [this.last.picks.length > 1 ? "Side by side:" : "There is only one to look at."], chips: [{ say: "Does it work?" }, { say: "Show others" }] };
  }

  on_thanks() {
    return { kind: "note", text: ["You’re welcome. Ask for another any time."] };
  }

  on_hello() {
    return { kind: "note", text: ["Hi. Tell me what you are working on, or what is going wrong, and I will find a skill for it."], chips: starters() };
  }

  on_about() {
    return {
      kind: "note",
      text: [
        "Say what you need in your own words, and I look through the catalog for skills that fit. I favor makers whose identity is verified, and skills with test results.",
        "I run inside this page. What you type is not sent anywhere.",
      ],
      chips: starters(),
    };
  }

  on_what_skill() {
    return {
      kind: "note",
      text: ["A skill is a folder of instructions, sometimes with small programs, that teaches Claude to do one kind of job well. Claude reads it when the job comes up. Skills work in Claude Code, and many also work in the Claude apps."],
      chips: starters(),
    };
  }

  on_what_verified() {
    return { kind: "note", text: ["Verified means the maker’s identity is confirmed: Anthropic, a plugin in Anthropic’s official marketplace, or a company with a verified account. It does not promise that a skill is good or safe, which is why test results are shown separately."] };
  }
}

/** "For unity", "in python", "but free": a few words that only make sense with what came before. */
function isRefinement(plain) {
  const words = plain.split(" ");
  if (words.length > 6) return false;
  return /^(but|and|also|for|in|with|without|using|on|not|no|i use|im using|its for|it is for|its a|specifically|preferably)\b/.test(plain) && !/^(for|in) (a|my) /.test(plain);
}

/**
 * The best match, then two worth knowing about: one with test results and one from a
 * verified maker if the best match lacks them, otherwise simply the next best.
 */
export function choose(rows, count = 3) {
  if (!rows.length) return [];
  const [best] = rows;
  const picks = [{ ...best, role: "best" }];
  const near = (row, share) => row.fit >= share * best.fit;
  const add = (role, fits, test) => {
    const row = picks.length < count && rows.find((r) => fits(r) && test(r.skill) && !picks.some((p) => p.skill.repo === r.skill.repo));
    if (row) picks.push({ ...row, role });
  };
  const tested = (s) => s.with !== null && s.with - s.without > 2;
  if (!tested(best.skill)) add("tested", (r) => near(r, 0.85) || r.fit >= CLEAR, tested);
  if (!VERIFIED.has(best.skill.tier)) add("verified", (r) => near(r, 0.8) || r.fit >= CLEAR, (s) => VERIFIED.has(s.tier));
  while (picks.length < count) {
    const before = picks.length;
    add("next", (r) => near(r, 0.7), (s) => !picks.some((p) => p.skill.slug === s.slug));
    if (picks.length === before) break;
  }
  return picks;
}

const STARTERS = [
  "My game world feels closed off",
  "I need a skill for web dev",
  "My essay sounds like AI",
  "Claude says it’s done but it isn’t",
  "Fill out a PDF form",
  "My site is slow",
  "Check my contract",
  "Nobody signs up on my site",
];

export function starters(count = 4, from = 0) {
  return Array.from({ length: count }, (_, n) => ({ say: STARTERS[(from + n) % STARTERS.length] }));
}
