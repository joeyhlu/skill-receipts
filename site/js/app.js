// Ties the page together: loading, links, and drawing the conversation.

import { get, receipt, unpack } from "./catalog.js";
import { day, full, h, icon, short } from "./dom.js";
import { how } from "./how.js";
import { badge, install, link, paper, proof, safety, sheet, tag, TOPICS } from "./receipt.js";
import { home, list } from "./shelf.js";
import { starters } from "./chat.js";

const $ = (id) => document.getElementById(id);
const wide = matchMedia("(min-width: 60rem)");

// The worker ------------------------------------------------------------------------------

const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
const waiting = new Map();
let tickets = 0;

worker.onmessage = ({ data: { ticket, result, error, loaded: share, wordsOnly } }) => {
  if (share !== undefined) return showLoading(share);
  if (wordsOnly) return showLoading(1, "The language model did not load, so I can only match words. Reload the page to try again.");
  const { resolve, reject } = waiting.get(ticket);
  waiting.delete(ticket);
  error === undefined ? resolve(result) : reject(new Error(error));
};

function ask(call, ...args) {
  return new Promise((resolve, reject) => {
    waiting.set(++tickets, { resolve, reject });
    worker.postMessage({ ticket: tickets, call, args });
  });
}

// The first visit downloads the language model. Later ones find it in the browser's cache.
let busy = "Loading the language model";

function showLoading(share, problem) {
  busy = share < 1 ? `Loading the language model, ${Math.floor(share * 100)}%` : "Looking";
  for (const line of document.querySelectorAll("#log .waiting p")) line.textContent = busy;
  $("loading").textContent = problem ?? (share < 1 ? `${busy}. You can ask already.` : "");
}

// Catalog and links -----------------------------------------------------------------------

let skills = [];
let byId = new Map();
let facts = null;

const loaded = (async () => {
  const raw = await get("catalog.json");
  facts = raw;
  skills = unpack(raw);
  byId = new Map(skills.map((skill) => [skill.id.toLowerCase(), skill]));
  $("count").textContent = `${full(raw.listed)} skills from ${full(raw.repositories)} GitHub repositories. ${full(raw.tested)} come with test results.`;
})();

const go = (text) => (location.hash = text ? `#/find/${encodeURIComponent(text)}` : "#/browse");
let drawn = null;

/** The parts of the address after "#/". */
function place() {
  let hash = location.hash;
  try {
    hash = decodeURIComponent(hash);
  } catch {
    // Somebody typed an address with a bare "%": take it as it is.
  }
  return hash.split("/").slice(1);
}

async function route({ focus = true } = {}) {
  const [page = "", ...rest] = place();
  const shelf = $("shelf");
  document.body.dataset.view = page === "" ? "ask" : page === "how" ? "how" : "shelf";
  for (const a of document.querySelectorAll("[data-nav]")) {
    a.toggleAttribute("aria-current", a.dataset.nav === document.body.dataset.view);
  }
  const key = page === "" ? "browse" : [page, ...rest].join("/");
  if (key === drawn) return;
  try {
    await loaded;
  } catch {
    shelf.replaceChildren(h("p", { class: "status" }, "The catalog did not load. Check your connection and reload the page."));
    return;
  }

  let view;
  let title = "";
  if (page === "skill") {
    const skill = byId.get(rest.join("/").toLowerCase());
    title = skill?.name;
    if (skill) {
      try {
        view = h("div", {}, h("a", { class: "backlink", href: `#/topic/${skill.topics[0]}` }, icon("back"), TOPICS[skill.topics[0]]), sheet(skill, await receipt(skill.id)));
      } catch {
        view = h("p", { class: "status" }, "This receipt did not load. Check your connection and try again.");
      }
    } else view = h("p", { class: "status" }, "This skill is no longer in the catalog. ", h("a", { href: "#/browse" }, "Browse the others"), ".");
  } else if (page === "how") {
    title = "How it works";
    view = how(facts);
  } else if (page === "topic" && TOPICS[rest[0]]) {
    title = TOPICS[rest[0]];
    view = list({ title, skills: skills.filter((s) => s.topics.includes(rest[0])), go });
  } else if (page === "find" && rest[0]) {
    const query = rest.join("/");
    title = `Search: ${query}`;
    shelf.setAttribute("aria-busy", "true");
    const found = await ask("find", query);
    shelf.removeAttribute("aria-busy");
    view = list({ title: `Results for “${query}”`, note: found.text && `Searched for “${found.text}”.`, skills: found.ids.map((n) => skills[n]), ranked: true, query, go });
  } else {
    view = home(skills, go);
  }
  // Another link may have been followed while this one loaded.
  const now = place().join("/") || "browse";
  if (now !== key) return;
  drawn = key;
  shelf.replaceChildren(view);
  shelf.scrollTop = 0;
  if (!wide.matches) scrollTo(0, 0);
  document.title = title ? `${title} · Skill Receipts` : "Skill Receipts: find a Claude skill and see if it works";
  if (focus && page) shelf.querySelector("h2[tabindex]")?.focus({ preventScroll: true });
}

let quiet = false; // set while the chat opens a receipt, so the question box keeps the focus
addEventListener("hashchange", () => {
  route({ focus: !quiet });
  quiet = false;
});

// The conversation ------------------------------------------------------------------------

const log = $("log");
const box = $("question");

const ROLES = { best: "Best match", tested: "Has test results", verified: "Verified maker", next: "Also fits" };
const UNSURE = { ...ROLES, best: "Closest match", next: "Also close" };

/** What a skill is known to change, in one sentence. */
function impact(skill) {
  const installs = skill.installs >= 1000 ? ` ${short(skill.installs)} installs.` : "";
  if (skill.with !== null) {
    const change = skill.with - skill.without;
    const [who, did, what] = skill.grade === 4 ? ["an independent test", "agents finished", "of runs"] : ["its author’s test", "Claude passed", "of checks"];
    if (Math.abs(change) <= 2) return `In ${who}, it made no real difference.${installs}`;
    if (change < 0) return `In ${who}, ${did} fewer ${what.slice(3)} with it: ${skill.with}% against ${skill.without}%.`;
    return `In ${who}, ${did} ${skill.with}% ${what} with it and ${skill.without}% without.`;
  }
  if (skill.grade === 2) return `Its author reports results. They are quoted on the receipt.${installs}`;
  return `No test results yet.${installs}`;
}

function pick({ skill, role }, first, roles) {
  const chosen = byId.get(skill.id.toLowerCase()) ?? skill;
  if (!first) {
    return h("li", {}, h("a", { class: "also", href: link(chosen) },
      h("span", { class: "role" }, roles[role]), h("span", { class: "name" }, chosen.name), h("span", { class: "by" }, chosen.publisher, badge(chosen)), tag(chosen)));
  }
  return h("li", {}, h("article", { class: `pick ${paper(chosen)}` },
    h("span", { class: "role" }, roles[role]),
    h("h3", {}, h("a", { href: link(chosen) }, chosen.name)),
    h("p", { class: "by" }, `By ${chosen.publisher}`, badge(chosen)),
    h("p", { class: "about" }, chosen.about),
    h("p", { class: "impact" }, impact(chosen)),
    h("a", { class: "button small", href: link(chosen) }, "See the receipt")));
}

function table(picks) {
  const all = picks.map((p) => p.skill);
  const line = (name, cell) => h("tr", {}, h("th", { scope: "row" }, name), all.map((s) => h("td", {}, cell(s))));
  return h("div", { class: "scroll" }, h("table", { class: "versus" },
    h("thead", {}, h("tr", {}, h("td"), all.map((s) => h("th", { scope: "col" }, h("a", { href: link(s) }, s.name))))),
    h("tbody", {},
      line("Maker", (s) => h("span", { class: "by" }, s.publisher, badge(s))),
      line("Test", (s) => (s.with === null ? "None yet" : `${s.without}% → ${s.with}%`)),
      line("Installs", (s) => (s.installs ? short(s.installs) : "Not counted")),
      line("Stars", (s) => short(s.stars)),
      line("Updated", (s) => day(s.pushed)))));
}

function answer(reply) {
  const parts = reply.text.map((line) => h("p", {}, line));
  const { skill, receipt: record, picks } = reply;
  // In doubt, what else it could mean comes before the skills. Then nobody has to scroll to correct it.
  const unsure = reply.kind === "picks" && !reply.strong;
  const [readings, others] = [true, false].map((first) => (reply.chips ?? []).filter((chip) => (unsure && Boolean(chip.need)) === first));
  if (readings.length) parts.push(chips(readings));
  if (reply.kind === "picks") parts.push(h("ul", { class: "picks" }, picks.map((p, n) => pick(p, n === 0, unsure ? UNSURE : ROLES))));
  if (reply.kind === "compare") parts.push(table(picks));
  if (reply.kind === "proof") {
    const slip = proof(skill, record).firstElementChild;
    parts.push(h("p", {}, h("b", {}, skill.name), ". ", impact(skill)), slip, h("p", {}, h("a", { href: link(skill) }, "See the whole receipt")));
  }
  if (reply.kind === "install") parts.push(h("p", {}, "To get ", h("b", {}, skill.name), ":"), install(skill, record));
  if (reply.kind === "safe") parts.push(h("p", {}, "About ", h("b", {}, skill.name), ":"), safety(skill, record));
  if (others.length) parts.push(chips(others));
  return h("div", { class: "bot" }, parts);
}

function chips(items) {
  return h("div", { class: "chips" }, items.map((chip) =>
    h("button", { type: "button", class: "chip", onclick: () => say(chip.say, chip.text && { text: chip.text, need: chip.need }) }, chip.say)));
}

/** `exact` repeats an earlier request with a chosen meaning instead of reading new words. */
async function say(text, exact) {
  text = text.trim();
  if (!text) return;
  for (const old of log.querySelectorAll(".chips")) old.remove();
  $("starters").hidden = true;
  const bot = h("div", { class: "bot waiting" }, h("p", {}, busy));
  log.append(h("div", { class: "you" }, h("p", {}, text)), bot);
  box.value = "";
  grow();
  if (document.body.dataset.view !== "ask" && !wide.matches) location.hash = "#/";
  reveal(bot);
  try {
    const reply = await (exact ? ask("say", exact.text, { need: exact.need }) : ask("say", text));
    const said = answer(reply);
    bot.replaceWith(said);
    reveal(said);
    if (reply.kind === "picks" && reply.strong && wide.matches) {
      quiet = link(reply.picks[0].skill) !== location.hash;
      location.hash = link(reply.picks[0].skill);
    }
  } catch {
    bot.classList.remove("waiting");
    bot.replaceChildren(h("p", {}, "Something went wrong while loading the catalog. Reload the page and ask again."));
  }
}

/** Scrolls so the newest question sits at the top and its answer reads downwards. */
function reveal(el) {
  const top = el.previousElementSibling ?? el;
  top.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
}

function grow() {
  box.style.height = "auto";
  box.style.height = `${Math.min(box.scrollHeight, 160)}px`;
}

box.addEventListener("input", grow);
box.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    say(box.value);
  }
});
$("say").addEventListener("submit", (event) => {
  event.preventDefault();
  say(box.value);
});

$("starters").replaceWith(Object.assign(chips(starters(5)), { id: "starters" }));
loaded.catch(() => ($("count").textContent = "The catalog did not load. Check your connection and reload the page."));
route({ focus: false });
if (wide.matches) box.focus();

// Inside the Windows app, Python adds window.pywebview.
if (window.pywebview) import("./desktop.js").then((m) => m.start());
else addEventListener("pywebviewready", () => import("./desktop.js").then((m) => m.start()), { once: true });
