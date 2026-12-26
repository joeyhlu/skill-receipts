// Scores the search against tests/queries.json: how often is a fitting skill first, or in the top three?
// Usage: node tests/judge.mjs [--show] [--at-least=90] [data folder]
// With --at-least it fails when fewer percent of the first answers fit, so a broken catalog is not published.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { unpack } from "../site/js/catalog.js";
import { Encoder } from "../site/js/embed.js";
import { Finder } from "../site/js/search.js";

export function load(data) {
  const json = (path) => JSON.parse(readFileSync(path, "utf8"));
  const bytes = (path) => new Uint8Array(readFileSync(path)).buffer;
  const raw = json(join(data, "catalog.json"));
  const finder = new Finder(unpack(raw), json(join(data, "situations.json")), raw.names);
  const model = fileURLToPath(new URL("../site/model/", import.meta.url));
  const encoder = new Encoder(json(join(model, "model.json")), bytes(join(model, "weights.bin")));
  finder.attach(encoder, new Int8Array(bytes(join(data, "vectors.bin"))), new Int8Array(bytes(join(data, "phrases.bin"))));
  return finder;
}

export function fits(skill, want) {
  return new RegExp(want, "i").test(`${skill.name} ${skill.slug.replace(/[-_]/g, " ")} ${skill.about.slice(0, 240)}`);
}

export function judge(finder, queries) {
  const rows = queries.map(({ q, want }) => {
    const found = finder.search(q, { limit: 3 });
    const good = found.rows.map((r) => fits(r.skill, want));
    return { q, found, good, first: good[0] ?? false, three: good.some(Boolean) };
  });
  const share = (key) => rows.filter((r) => r[key]).length / rows.length;
  return { rows, first: share("first"), three: share("three") };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const flags = process.argv.slice(2).filter((a) => a.startsWith("--"));
  const folder = process.argv.slice(2).find((a) => !a.startsWith("--")) ?? fileURLToPath(new URL("../site/data", import.meta.url));
  let started = performance.now();
  const finder = load(folder);
  console.log(`ready in ${Math.round(performance.now() - started)} ms, ${finder.skills.length} skills`);
  const { queries } = JSON.parse(readFileSync(new URL("./queries.json", import.meta.url), "utf8"));
  started = performance.now();
  const result = judge(finder, queries);
  const pace = (performance.now() - started) / queries.length;
  const first = Math.round(result.first * 100);
  console.log(`first ${first}%, top three ${Math.round(result.three * 100)}% of ${queries.length} (${pace.toFixed(0)} ms each)`);
  if (first < Number(flags.find((f) => f.startsWith("--at-least="))?.slice(11) ?? 0)) process.exitCode = 1;
  if (flags.includes("--show")) {
    for (const row of result.rows) {
      const { request, situation, likeness, rows } = row.found;
      console.log(`${row.first ? "  " : row.three ? "~ " : "X "}${row.q}${request.changed ? `  [${request.text}]` : ""}  <${situation?.id ?? "?"} ${likeness.toFixed(2)}>`);
      rows.forEach((r, n) => console.log(`      ${row.good[n] ? "+" : "-"} ${r.score.toFixed(2)} ${r.fit.toFixed(2)} ${r.skill.id} [${r.skill.tier} g${r.skill.grade}] ${r.skill.about.slice(0, 80)}`));
    }
  }
}
