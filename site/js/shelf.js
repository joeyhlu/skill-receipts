// The catalog: topics, search results and filters.

import { full, h, icon, plural, short } from "./dom.js";
import { badge, link, tag, TOPICS, VERIFIED } from "./receipt.js";

const PAGE = 30;

const gain = (skill) => (skill.with === null ? -1000 : (skill.with - skill.without) * Math.min(1, (skill.cases ?? 1) / 5));

const SORTS = {
  best: { label: "Best overall", by: (a, b) => b.prior - a.prior, mix: true },
  tests: { label: "Test results", by: (a, b) => gain(b) - gain(a) || b.prior - a.prior },
  installs: { label: "Most installs", by: (a, b) => (b.installs ?? 0) - (a.installs ?? 0) || b.stars - a.stars },
  stars: { label: "Most stars", by: (a, b) => b.stars - a.stars || b.prior - a.prior },
  fresh: { label: "Recently updated", by: (a, b) => (a.pushed < b.pushed ? 1 : a.pushed > b.pushed ? -1 : b.prior - a.prior) },
};

/** Some publishers have a hundred skills that score the same. Each one more moves down a little. */
function mixed(skills) {
  const seen = new Map();
  const places = new Map();
  for (const skill of skills) {
    const before = seen.get(skill.publisher) ?? 0;
    seen.set(skill.publisher, before + 1);
    places.set(skill, skill.prior - 0.02 * before);
  }
  return skills.sort((a, b) => places.get(b) - places.get(a));
}

// Kept while someone moves between the list and a receipt.
const choice = { verified: false, tested: false, sort: "best" };

export function row(skill) {
  return h("li", {}, h("a", { class: "row", href: link(skill) },
    h("span", { class: "what" },
      h("span", { class: "name" }, skill.name),
      h("span", { class: "by" }, skill.publisher, badge(skill)),
      h("span", { class: "about" }, skill.about),
      h("span", { class: "facts" }, [skill.topics.map((topic) => TOPICS[topic]).join(" and "), skill.installs >= 100 && `${short(skill.installs)} installs`, `${short(skill.stars)} stars`].filter(Boolean).join(", ")),
    ),
    tag(skill),
  ));
}

export function searchBox(value, go) {
  const input = h("input", { type: "search", id: "find", value, placeholder: "unity, invoices, sql", autocomplete: "off", spellcheck: "false" });
  return h("form", { class: "find", role: "search", onsubmit: (event) => { event.preventDefault(); go(input.value.trim()); } },
    h("label", { for: "find" }, "Search the catalog"),
    h("div", { class: "line" }, input, h("button", { class: "button quiet", type: "submit" }, "Search")));
}

/** Landing view: every topic, then the skills with the strongest receipts. */
export function home(skills, go) {
  const counts = {};
  for (const topic of skills.flatMap((s) => s.topics)) counts[topic] = (counts[topic] ?? 0) + 1;
  const strong = skills.filter((s) => VERIFIED.has(s.tier) && s.with !== null && s.with - s.without > 2 && (s.cases ?? 0) >= 3);
  const shown = onePerRepository(strong.sort(SORTS.best.by)).slice(0, 12);
  return h("div", { class: "home" },
    searchBox("", go),
    h("nav", { "aria-label": "Topics" }, h("ul", { class: "topics" }, Object.entries(TOPICS).filter(([key]) => counts[key]).map(([key, name]) =>
      h("li", {}, h("a", { href: `#/topic/${key}` }, name, " ", h("span", {}, full(counts[key]))))))),
    h("h2", {}, "Tested skills from verified makers"),
    h("ul", { class: "rows" }, shown.map(row)),
  );
}

function onePerRepository(skills) {
  const seen = new Map();
  return skills.filter((s) => {
    const count = seen.get(s.publisher) ?? 0;
    seen.set(s.publisher, count + 1);
    return count < 2;
  });
}

/** A list with filters. `ranked` keeps the order of a search until another sort is chosen. */
export function list({ title, note, skills, ranked, query, go }) {
  const rows = h("ul", { class: "rows" });
  const status = h("p", { class: "status", role: "status" });
  const more = h("button", { type: "button", class: "button quiet", onclick: () => draw(true) }, "Show more");
  let shown = 0;
  let sort = ranked ? "match" : choice.sort;

  function current() {
    const kept = skills.filter((s) => (!choice.verified || VERIFIED.has(s.tier)) && (!choice.tested || s.with !== null));
    if (sort === "match") return kept;
    kept.sort(SORTS[sort].by);
    return SORTS[sort].mix ? mixed(kept) : kept;
  }

  function draw(extend) {
    const all = current();
    if (!extend) {
      shown = 0;
      rows.replaceChildren();
    }
    const next = all.slice(shown, shown + PAGE);
    rows.append(...next.map(row));
    if (extend) rows.children[shown]?.querySelector("a").focus();
    shown += next.length;
    more.hidden = shown >= all.length;
    status.textContent = all.length ? plural(all.length, "skill") : "Nothing here matches these filters.";
  }

  const toggle = (key, label) =>
    h("label", { class: "toggle" }, h("input", { type: "checkbox", checked: choice[key], onchange: (event) => { choice[key] = event.target.checked; draw(); } }), label);
  const options = [ranked && ["match", "Best match"], ...Object.entries(SORTS).map(([key, { label }]) => [key, label])].filter(Boolean);
  const order = h("select", { id: "sort", onchange: (event) => { sort = event.target.value; if (sort !== "match") choice.sort = sort; draw(); } },
    options.map(([key, label]) => h("option", { value: key, selected: key === sort }, label)));

  draw();
  return h("div", { class: "list" },
    searchBox(query ?? "", go),
    h("a", { class: "backlink", href: "#/browse" }, icon("back"), "All topics"),
    h("h2", { tabindex: "-1" }, title),
    note && h("p", { class: "note" }, note),
    h("div", { class: "filters" }, toggle("verified", "Verified makers"), toggle("tested", "With test results"), h("label", { class: "sort", for: "sort" }, "Sort by ", order)),
    status, rows, more,
  );
}
