// Tests of the code that runs in the page. Run with: node --test tests/site.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { crc32, unpack } from "../site/js/catalog.js";
import { Chat, choose } from "../site/js/chat.js";
import { Encoder } from "../site/js/embed.js";
import { Finder, STEP } from "../site/js/search.js";
import { purpose, slips, Speller, stem, tokens } from "../site/js/text.js";

const read = (path) => readFileSync(new URL(path, import.meta.url));

// A stand-in for the language model: words that mean the same share a direction.
const MEANINGS = [
  "game world map level explore open closed small", "web website frontend page dev site", "pdf form document fill",
  "essay writing ai human humanize text sounds", "contract legal nda clause", "crash launch start error",
];
const DICTIONARY = new Set(("a i my is it for so not being need the and in with skill game open world feels closed web dev website pdf " +
  "form fill out essay sounds like ai contract check unity explore does work how do install safe other show compare them only " +
  "verified thanks what second one tested phone call calls notes filler helper maker aide power users new app").split(" "));

const encoder = {
  dims: MEANINGS.length,
  knows: (word) => DICTIONARY.has(word),
  question(text) {
    const words = tokens(text);
    const vector = Float32Array.from(MEANINGS, (row) => words.filter((w) => row.split(" ").includes(w)).length);
    const length = Math.hypot(...vector) || 1;
    return vector.map((x) => x / length);
  },
};

// One number can be as high as 1 here, which is more than a byte holds in the real files.
const bytes = (texts) => {
  const out = new Array(texts.length * encoder.dims).fill(0);
  texts.forEach((text, n) => encoder.question(text).forEach((x, d) => (out[n * encoder.dims + d] = Math.round(x / STEP))));
  return Int16Array.from(out);
};

function skill(id, about, more = {}) {
  const [owner, repo, slug] = id.split("/");
  return { id, slug, name: slug, repo: `${owner}/${repo}`, publisher: owner, about, tier: "community", grade: 0, with: null, without: null, cases: null, installs: null, stars: 10, prior: 0.1, topics: ["games"], ...more };
}

const SKILLS = [
  skill("ann/games/level-design", "Design game levels and maps that players want to explore. Use for world layout in any game."),
  skill("big/kit/open-world", "Build an open game world: map layout, landmarks and points of interest.", { tier: "maker", prior: 0.5 }),
  skill("cat/tested/world-builder", "Game world building for map and level work.", { grade: 3, without: 40, with: 90, cases: 5, prior: 0.3 }),
  skill("dan/puzzles/puzzle-maker", "Make puzzle games. Not for open world maps or exploration."),
  skill("anthropics/skills/pdf", "Read a PDF file and fill out any PDF form.", { tier: "anthropic", prior: 0.9, topics: ["docs"] }),
  skill("eve/web/frontend", "Build a website or web page with a modern frontend.", { tier: "official", prior: 0.7, topics: ["web"] }),
  skill("fay/calls/twilio-notes", "Turn Twilio phone calls into notes.", { publisher: "Twilio", tier: "maker" }),
  skill("gil/calls/call-notes", "Turn phone calls into notes."),
];

const SITUATIONS = [
  { id: "open", cat: "games", means: "your game’s world feels small or closed", says: ["my game is not open", "game world feels closed"], find: ["open world game map layout explore"], or: "crash" },
  { id: "crash", cat: "games", means: "your game will not start", says: ["game will not open", "game crashes on launch"], find: ["game crash launch error"] },
  { id: "pdf", cat: "docs", means: "you have a PDF form to fill in", says: ["fill out a pdf form"], find: ["pdf form fill"] },
];

function finder() {
  const made = new Finder(SKILLS, SITUATIONS, ["twilio", "unity"]);
  made.attach(encoder, bytes(SKILLS.map((s) => `${s.slug.replace(/-/g, " ")} ${purpose(s.about)}`)), bytes(SITUATIONS.flatMap((s) => [...s.says, ...s.find])));
  return made;
}

const chat = () => new Chat(finder(), async (s) => ({ id: s.id, results: [] }));
const names = (reply) => reply.picks.map((p) => p.skill.slug);

test("words: names of languages and products survive", () => {
  assert.deepEqual(tokens("C++ and Node.js on K8s, isn’t it?"), ["cpp", "and", "nodejs", "on", "kubernetes", "isnt", "it"]);
  assert.deepEqual(tokens("post to tik tok"), ["post", "to", "tiktok"]);
  assert.deepEqual(tokens("Café naïve"), ["cafe", "naive"]);
});

test("the language model gives the same vectors as the scraper's", () => {
  const model = new Encoder(JSON.parse(read("../site/model/model.json")), new Uint8Array(read("../site/model/weights.bin")).buffer);
  for (const { text, pieces, vector } of JSON.parse(read("vectors.json"))) {
    assert.deepEqual(model.pieces(text), pieces);
    model.encode(text).forEach((x, d) => assert.ok(Math.abs(x - vector[d] * STEP) < 0.003, `${text}: ${x} is not ${vector[d] * STEP}`));
  }
});

test("words: stems are the same as the scraper's", () => {
  for (const [word, cut] of JSON.parse(read("words.json"))) assert.equal(stem(word), cut);
});

test("words: different forms share a stem", () => {
  for (const [a, b] of [["debugging", "debug"], ["websites", "website"], ["stories", "story"], ["optimise", "optimize"]]) assert.equal(stem(a), stem(b));
  assert.notEqual(stem("news"), stem("new"));
});

test("words: what a skill is not for is left out", () => {
  assert.equal(purpose("Designs arenas. NOT for puzzle or node.js games. Use it often.").replace(/\s+/g, " "), "Designs arenas. . Use it often.");
  assert.equal(purpose("Do not use when it rains"), " ");
  assert.equal(purpose("Works well for notes."), "Works well for notes.");
});

test("spelling: swapped and missing letters weigh less than wrong and extra ones", () => {
  const [swapped, missing, wrong, extra] = [slips("teh", "the", 2), slips("lawer", "lawyer", 2), slips("lawer", "layer", 2), slips("thibng", "thing", 2)];
  assert.ok(missing < swapped && swapped < wrong);
  assert.equal(wrong, 1);
  assert.equal(extra, 1);
  assert.equal(slips("cat", "elephant", 2), 3);
});

test("spelling: typos are repaired, real words and unknown names are not", () => {
  const speller = finder().speller;
  const fix = (text) => speller.fix(tokens(text)).join(" ");
  assert.equal(fix("i need a skil lfor web dev"), "i need a skill for web dev");
  assert.equal(fix("my gmae"), "my game");
  assert.equal(fix("teh phnoe"), "the phone");
  assert.equal(fix("the best ksill"), "the best skill");
  assert.equal(fix("k8s and zyx9"), "kubernetes and zyx9");
  assert.equal(new Speller(new Map([["judge", 900]]), () => false).fix(["juggle"])[0], "juggle", "two slips are too many for a short word");
  assert.equal(new Speller(new Map([["design", 900], ["sing", 9]]), () => false).fix(["desing"])[0], "design");
  assert.ok(speller instanceof Speller);
});

test("search: finds by meaning, not only by shared words", () => {
  const { rows, situation } = finder().search("my game is not being so open");
  assert.equal(situation.id, "open");
  assert.equal(rows[0].skill.slug, "open-world");
  assert.ok(!rows.slice(0, 3).some((r) => r.skill.slug === "puzzle-maker"), "a skill that says it is not for this must not rank");
});

test("search: a product's own skill needs the product to be named", () => {
  const found = finder();
  assert.equal(found.search("turn phone calls into notes").rows[0].skill.slug, "call-notes");
  assert.equal(found.search("twilio calls into notes").rows[0].skill.slug, "twilio-notes");
});

/** How well skills fit a request, by slug, when a few are added to the usual ones. */
function fits(text, added, situations = SITUATIONS, products = []) {
  const skills = [...added, ...SKILLS];
  const made = new Finder(skills, situations, products);
  made.attach(encoder, bytes(skills.map((s) => `${s.slug.replace(/-/g, " ")} ${s.about}`)), bytes(situations.flatMap((s) => [...s.says, ...s.find])));
  return Object.fromEntries(made.search(text).rows.map((r) => [r.skill.slug, r.fit]));
}

test("search: a skill for one country or language waits until it is named", () => {
  const added = [
    skill("ida/a/contract-check", "Check a legal contract."),
    skill("ida/b/contract-check-swiss", "Check a legal contract."),
    skill("ida/c/contract-review", "Revisar un contract legal para una empresa, con las notas que el equipo pide."),
    skill("ida/d/contract-notes", "検討用のメモ legal contract. Use when a contract needs a check."),
  ];
  const plain = fits("check my legal contract", added);
  assert.ok(plain["contract-check"] > plain["contract-check-swiss"] + 0.1);
  assert.ok(plain["contract-check"] > plain["contract-review"] + 0.1);
  assert.ok(plain["contract-check"] > plain["contract-notes"] + 0.1, "a description that starts in Japanese");
  const named = fits("check my legal contract in switzerland", added);
  assert.ok(named["contract-check-swiss"] >= named["contract-check"], "the country counts under either of its names");
});

test("search: a skill for one product waits until it is named, unless it lists several", () => {
  const added = [
    skill("lou/a/form-filler", "Fill a PDF form in Acrobat."),
    skill("lou/b/form-helper", "Fill a PDF form in Acrobat, Preview or Okular."),
    skill("lou/power-kit/form-maker", "Fill a PDF form in a new Power Apps app."),
    skill("lou/power-kit/form-aide", "Fill a PDF form for power users."),
    ...Array.from({ length: 30 }, (_, n) => skill(`m${n}/tips/power-notes`, "Notes with power.")), // so it is an ordinary word
  ];
  const products = ["Acrobat", "Preview", "Okular", "PDFs", "SEO"];
  const plain = fits("fill a pdf form", added, SITUATIONS, products);
  assert.ok(plain["form-helper"] > plain["form-filler"] + 0.1);
  assert.ok(plain["form-aide"] > plain["form-maker"] + 0.1, "a word of the maker's name counts when it is written as a name");
  assert.ok(fits("fill a pdf form in acrobat", added, SITUATIONS, products)["form-filler"] > plain["form-filler"] + 0.1);
});

test("search: once skills clearly fit, who vouches for them decides", () => {
  const closer = skill("max/a/pdf-form-fill", "Fill a PDF form.", { topics: ["docs"], prior: 0.05 });
  const added = [closer, skill("max/b/pages", "Read, merge and fill any PDF form or other document.", { topics: ["docs"], prior: 0.9, tier: "anthropic" })];
  const made = new Finder([...added, ...SKILLS.slice(0, 4)], SITUATIONS, []);
  made.attach(encoder, bytes(made.skills.map((s) => `${s.slug.replace(/-/g, " ")} ${s.about}`)), bytes(SITUATIONS.flatMap((s) => [...s.says, ...s.find])));
  const rows = made.search("fill out a pdf form").rows;
  assert.equal(rows[0].skill.slug, "pages");
  assert.ok(rows.find((r) => r.skill === closer).fit > rows[0].fit);
});

test("search: a made-up name is a name, and two words in one are not", () => {
  const added = [skill("jo/a/pdf-zorbify", "Fill a PDF form."), skill("jo/b/pdf-openworld", "Fill a PDF form.")];
  const found = fits("fill a pdf form", added);
  assert.ok(found["pdf-openworld"] > found["pdf-zorbify"] + 0.1);
  assert.ok(fits("fill a pdf form with zorbify", added)["pdf-zorbify"] > found["pdf-zorbify"]);
});

test("search: of several needs in a situation, the one closest to the request counts most", () => {
  const situations = [{ id: "launch", cat: "games", means: "you are launching something", says: ["launch my game", "launch my website"], find: ["website frontend page", "game world level"] }];
  const added = [skill("kim/a/page-maker", "Website frontend page."), skill("kim/b/level-maker", "Game world level.")];
  const [game, site] = [fits("launch my game", added, situations), fits("launch my website", added, situations)];
  assert.ok(game["level-maker"] > (game["page-maker"] ?? 0));
  assert.ok(site["page-maker"] > (site["level-maker"] ?? 0));
});

test("search: a long request is also read part by part, a short one is not", () => {
  const found = finder();
  const story = "my web dev website is for a game world with a contract in it, i need the pdf form fill out";
  assert.equal(found.search(story).situation.id, "pdf");
  assert.ok(found.search(story).likeness > found.search(story.replace(",", "")).likeness + 0.1);
  assert.equal(found.search("web dev, pdf form").likeness, found.search("web dev pdf form").likeness);
});

test("search: skills for attacking something come up only when asked for", () => {
  const skills = [skill("hal/hack-skills/form-injection", "Attack techniques for a PDF form: fill it with code."), ...SKILLS];
  const made = new Finder(skills, SITUATIONS, []);
  made.attach(encoder, bytes(skills.map((s) => `${s.slug.replace(/-/g, " ")} ${s.about}`)), bytes(SITUATIONS.flatMap((s) => [...s.says, ...s.find])));
  const fit = (text) => made.search(text).rows.find((r) => r.skill.slug === "form-injection")?.fit ?? 0;
  assert.ok(fit("attack a pdf form") > fit("fill a pdf form") + 0.2);
});

test("picks: best first, then one with test results, never two from one repository", () => {
  const row = (id, fit, more) => ({ fit, skill: skill(id, "", more) });
  const picks = choose([row("a/one/x", 1), row("a/one/y", 0.99), row("b/two/z", 0.9, { with: 90, without: 50 }), row("c/three/w", 0.9, { tier: "maker" })]);
  assert.deepEqual(picks.map((p) => [p.skill.slug, p.role]), [["x", "best"], ["z", "tested"], ["w", "verified"]]);
  assert.deepEqual(choose([]), []);
});

test("picks: a proven or verified skill that clearly fits is shown even if others come closer", () => {
  const row = (id, fit, more) => ({ fit, skill: skill(id, "", more) });
  const rows = [row("a/one/pdf", 1.9), row("b/two/fill", 1.8), row("c/three/pdf", 1.2, { with: 90, without: 50, tier: "anthropic" }), row("d/four/other", 1.0, { tier: "maker" })];
  assert.deepEqual(choose(rows).map((p) => [p.skill.id, p.role]), [["a/one/pdf", "best"], ["c/three/pdf", "tested"], ["b/two/fill", "next"]]);
});

test("picks: a test that showed no gain is not a reason to recommend", () => {
  const row = (id, fit, more) => ({ fit, skill: skill(id, "", more) });
  const picks = choose([row("a/one/x", 1), row("b/two/z", 0.95, { with: 50, without: 50 })]);
  assert.deepEqual(picks.map((p) => p.role), ["best", "next"]);
});

test("chat: the two requests from the project's brief", async () => {
  const talk = chat();
  const web = await talk.reply("i need a skil lfor web dev");
  assert.equal(names(web)[0], "frontend");
  const game = await talk.reply("my game is not being so open");
  assert.equal(names(game)[0], "open-world");
  assert.match(game.text[0], /world feels small or closed/);
  assert.ok(game.chips.some((c) => c.need === "crash"), "offers the other reading");
});

test("chat: in doubt it offers the other readings, and takes the one that is picked", async () => {
  const talk = chat();
  const unsure = await talk.reply("game world with a pdf form and a contract");
  const others = unsure.chips.filter((c) => c.need);
  assert.deepEqual([unsure.situation.id, ...others.map((c) => c.need)].sort(), ["crash", "open", "pdf"]);
  assert.ok(others.every((c) => c.say.startsWith("No, ")));
  const [{ need, text }] = others;
  const picked = talk.search(text, { need });
  assert.equal(picked.situation.id, need);
  assert.ok(!picked.chips.some((c) => c.need), "no doubt is left once someone has picked");
  assert.ok(!(await chat().reply("fill out a pdf form")).chips.some((c) => c.need));
  const lost = await chat().reply("web contract pdf");
  assert.equal(lost.situation, null);
  assert.equal(lost.chips[0].say, "You have a PDF form to fill in", "without a first reading there is nothing to say no to");
});

test("chat: follow-ups are about the last pick", async () => {
  const talk = chat();
  const first = await talk.reply("game world feels closed");
  assert.equal((await talk.reply("does it work?")).skill.slug, names(first)[0]);
  assert.equal((await talk.reply("how do i install the second one")).skill.slug, names(first)[1]);
  assert.equal((await talk.reply("is it safe?")).kind, "safe");
  assert.equal((await talk.reply("compare them")).kind, "compare");
  assert.equal((await talk.reply("thanks!")).kind, "note");
});

test("chat: every button it offers is understood", async () => {
  for (const [label, kind] of [["Does it work?", "proof"], ["How do I install it?", "install"], ["Is it safe?", "safe"], ["Verified makers only", "picks"]]) {
    const talk = chat();
    const first = await talk.reply("game world feels closed");
    assert.ok(first.chips.some((c) => c.say === label), label);
    assert.equal((await talk.reply(label)).kind, kind, label);
  }
  const talk = chat();
  assert.ok((await talk.reply("game world feels closed")).chips.some((c) => c.say === "Show others"));
  assert.match((await talk.reply("Show others")).text[0], /everything I have/);
});

test("chat: more never repeats itself, and says when it runs out", async () => {
  const talk = chat();
  const seen = names(await talk.reply("notes of phone calls for my game world"));
  let reply = await talk.reply("show others");
  for (; reply.picks; reply = await talk.reply("show others")) {
    assert.ok(!names(reply).some((n) => seen.includes(n)));
    seen.push(...names(reply));
  }
  assert.match(reply.text[0], /everything I have/);
  assert.equal((await talk.reply("is it safe?")).kind, "safe", "still knows what we were talking about");
});

test("chat: filters keep the request", async () => {
  const talk = chat();
  await talk.reply("game world feels closed");
  const verified = await talk.reply("only verified ones");
  assert.ok(verified.picks.every((p) => ["anthropic", "official", "maker"].includes(p.skill.tier)));
  const tested = await talk.reply("only tested ones");
  assert.deepEqual(names(tested), ["world-builder"]);
});

test("chat: follow-up words mean nothing special without a pick", async () => {
  assert.equal((await chat().reply("is it safe?")).kind, "note");
  assert.equal((await chat().reply("hello")).kind, "note");
  assert.equal((await chat().reply("   ")).kind, "note");
  assert.equal((await chat().reply("i need a skill")).kind, "note");
});

test("chat: admits when nothing fits", async () => {
  const reply = await chat().reply("quantum llama taxidermy");
  assert.ok(reply.kind === "note" || !reply.strong);
});

test("catalog: rows become skills", () => {
  const raw = {
    fields: ["slug", "name", "repo", "publisher", "tier", "topic", "topic2", "grade", "without", "with", "cases", "installs", "prior", "about"],
    repos: [["a/b", 5, "2026-01-02", "MIT", "main"]], publishers: ["Ann"],
    skills: [["pdf", 0, 0, 0, 2, "docs", 0, 3, 20, 80, 4, null, 0.4, "Reads PDFs"]],
  };
  const [one] = unpack(raw);
  assert.deepEqual(one.topics, ["docs"]);
  assert.deepEqual([one.id, one.name, one.tier, one.publisher, one.branch, one.with], ["a/b/pdf", "pdf", "maker", "Ann", "main", 80]);
});

test("catalog: the same checksum as Python's zlib", () => {
  assert.equal(crc32("123456789"), 0xcbf43926);
});
