// Draws a skill's receipt: who made it, what the tests say, who uses it, how to get it.

import { copyButton, day, full, h, icon, plural, short, svg } from "./dom.js";

export const TIER = {
  anthropic: { short: "Made by Anthropic", long: "Anthropic made this skill." },
  official: { short: "Official marketplace", long: "Anthropic lists this in its official plugin marketplace." },
  maker: { short: "Verified maker", long: "The maker’s identity is confirmed: GitHub verified their website, or skills.sh lists them as an official source." },
  screened: { short: "Screened", long: "This passed the automated security scan of Anthropic’s community marketplace. Nobody has confirmed who made it." },
  community: { short: "Unverified maker", long: "Nobody has confirmed who made this." },
};

export const VERIFIED = new Set(["anthropic", "official", "maker"]);

/** Who vouches for the maker. OpenAI's plugin directory also holds the work of partners. */
const vouched = (skill) =>
  skill.repo === "openai/plugins" && skill.publisher !== "OpenAI" ? `OpenAI publishes this in its plugin directory and names ${skill.publisher} as the developer.` : TIER[skill.tier].long;

export function badge(skill) {
  return h("span", { class: `badge ${skill.tier}`, title: vouched(skill) }, VERIFIED.has(skill.tier) && icon("check"), TIER[skill.tier].short);
}

/** Which paper a skill's strongest evidence is printed on. */
export function paper(skill) {
  if (skill.grade === 4) return "white";
  if (skill.grade >= 2) return "canary";
  return skill.installs >= 1000 ? "pink" : "blank";
}

/** The strongest thing known about a skill, as a scrap of paper in the color of its source. */
export function tag(skill) {
  if (skill.with !== null) {
    const who = skill.grade === 4 ? "Independent test" : "Author’s test";
    return h("span", { class: `tag ${paper(skill)}` }, h("small", {}, who), h("b", {}, `${skill.without}%`, h("i", { "aria-label": "to" }, " → "), `${skill.with}%`));
  }
  if (skill.grade === 2) return h("span", { class: "tag canary" }, h("small", {}, "Author’s claim"), h("b", {}, "See quote"));
  if (skill.installs >= 1000) return h("span", { class: "tag pink" }, h("small", {}, "Installs"), h("b", {}, short(skill.installs)));
  return h("span", { class: "tag none" }, h("small", {}, "No test yet"));
}

export const link = (skill) => `#/skill/${skill.id}`;

export function source(skill, receipt) {
  const folder = receipt.path.split("/").slice(0, -1).join("/");
  const at = `https://github.com/${skill.repo}`;
  return {
    file: `${at}/blob/${skill.branch}/${encodeURI(receipt.path)}`,
    folder: folder ? `${at}/tree/${skill.branch}/${encodeURI(folder)}` : at,
  };
}

const out = (href, text) => h("a", { href, target: "_blank", rel: "noopener" }, text, icon("out"));

// Proof -----------------------------------------------------------------------------------

function bars(without, withIt) {
  const bar = (label, value, kind) =>
    h("div", { class: `bar ${kind}` }, h("span", {}, label), h("span", { class: "track" }, h("span", { class: "fill", style: { "--share": `${value}%` } })), h("b", {}, `${value}%`));
  return h("div", { class: "bars" }, bar("Without the skill", without, "off"), bar("With the skill", withIt, "on"));
}

const percent = (share) => Math.round(share * 100);

function verdict(gain) {
  if (gain > 2) return null;
  return gain < -2 ? "Results were worse with the skill in this test." : "The skill made no real difference in this test.";
}

function independent(skill, result) {
  const [a, b] = [percent(result.without), percent(result.with)];
  const shared = result.tasks.filter((t) => t.together > 1).length;
  const notes = [];
  if (result.version) notes.push(`The version tested was from ${day(result.version.date)}. The skill has changed since.`);
  if (shared) notes.push(`${shared === result.tasks.length ? (shared === 1 ? "The task gave" : "Every task gave") : `${plural(shared, "task")} gave`} the agent several skills at once, so the credit is shared.`);
  if (skill.repo.endsWith("/skillsbench")) notes.push("SkillsBench also hosts this skill, so it was picked to suit the task.");
  return h("section", { class: "slip white" },
    h("h3", {}, "Independent test"),
    h("p", {}, `SkillsBench ran the same ${result.tasks.length === 1 ? "task" : "tasks"} with and without this skill. Share of runs that finished the job:`),
    bars(a, b),
    verdict(b - a) && h("p", { class: "flat" }, verdict(b - a)),
    h("p", { class: "fine" }, `${plural(result.scenarios, "task")}, ${plural(result.runs, "run")}, up to ${plural(result.setups, "AI setup")}.`, notes.map((note) => ` ${note}`)),
    h("details", {}, h("summary", {}, result.tasks.length === 1 ? "See the task" : `See all ${result.tasks.length} tasks`),
      h("div", { class: "scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, ["Task", "Without", "With", "Runs"].map((name) => h("th", { scope: "col" }, name)))),
        h("tbody", {}, result.tasks.map((t) => h("tr", {}, h("td", {}, out(t.url, t.about)), h("td", {}, `${percent(t.without)}%`), h("td", {}, `${percent(t.with)}%`), h("td", {}, t.runs))))))),
  );
}

function authors(skill, result) {
  const [a, b] = [percent(result.without), percent(result.with)];
  const size = [result.scenarios && plural(result.scenarios, "test case"), result.runs && plural(result.runs, "run"), result.model && `using ${result.model}`, result.date && day(result.date)].filter(Boolean);
  const file = `https://github.com/${result.repo ?? skill.repo}/blob/${result.repo ? "HEAD" : skill.branch}/${encodeURI(result.path)}`;
  return h("section", { class: "slip canary" },
    h("h3", {}, "The author’s own test"),
    h("p", {}, "Claude did the same jobs with and without the skill. Share of checks it passed:"),
    bars(a, b),
    verdict(b - a) && h("p", { class: "flat" }, verdict(b - a)),
    result.checks?.length > 0 && [h("p", { class: "lead" }, "Passed with the skill, failed without it:"), h("ul", { class: "ticks" }, result.checks.map((text) => h("li", {}, icon("check"), h("span", {}, text))))],
    h("p", { class: "fine" }, size.length > 0 && `${size.join(", ")}. `, "The author wrote both the skill and the test, so read it as a good sign, not as proof. ", out(file, "Test file")),
  );
}

function claimed(skill, receipt) {
  const file = `https://github.com/${skill.repo}/blob/${skill.branch}/${encodeURI(receipt.readme)}`;
  return h("section", { class: "slip canary" },
    h("h3", {}, "In the author’s words"),
    receipt.claims.map((text) => h("blockquote", {}, text)),
    h("p", { class: "fine" }, "Quoted from the README. I have not checked it. ", out(file, "Read it there")),
  );
}

function weekly(counts) {
  const top = Math.max(...counts, 1);
  const wide = 26;
  const chart = svg("svg", { viewBox: `0 0 ${counts.length * wide} 64`, class: "weeks", role: "img", "aria-label": `Installs per week, oldest first: ${counts.map(full).join(", ")}` });
  counts.forEach((count, n) => {
    const tall = Math.max(2, (count / top) * 56);
    const column = svg("path", { d: `M${n * wide + 4} 64v${-(tall - 3)}q0-3 3-3h12q3 0 3 3v${tall - 3}z` });
    const label = svg("title");
    label.textContent = `${full(count)} installs, ${n === counts.length - 1 ? "latest week" : plural(counts.length - 1 - n, "week") + " earlier"}`;
    chart.append(svg("g", {}, svg("rect", { x: n * wide, y: 0, width: wide, height: 64, fill: "transparent" }), column, label));
  });
  return h("figure", {}, h("figcaption", {}, `Installs per week, last ${counts.length} weeks`), h("div", { class: "weekrow" }, h("span", {}, short(counts[0])), chart, h("span", {}, short(counts.at(-1)))));
}

function usage(skill, receipt) {
  const plugin = receipt.plugin;
  const facts = [
    receipt.sh_installs && ["Installs through skills.sh", full(receipt.sh_installs)],
    plugin?.installs && [receipt.shelf > 1 ? `Installs of the “${plugin.title}” plugin it is part of` : "Installs from Anthropic’s marketplace", full(plugin.installs)],
    ["Stars on GitHub", full(skill.stars)],
    receipt.copies > 2 && ["Copied into other repositories", full(receipt.copies)],
  ].filter(Boolean);
  return h("section", { class: "slip pink" },
    h("h3", {}, "Who uses it"),
    h("dl", {}, facts.map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, value)))),
    receipt.weekly?.length > 2 && weekly(receipt.weekly),
    h("p", { class: "fine" }, receipt.shelf > 1 && `The stars are for its whole repository, which holds ${plural(receipt.shelf, "skill")}. `, "Popularity shows that people try a skill. It does not show that it helps."),
  );
}

export function proof(skill, receipt) {
  const results = receipt.results ?? [];
  const slips = [
    ...results.filter((r) => r.by === "SkillsBench").map((r) => independent(skill, r)),
    ...results.filter((r) => r.by !== "SkillsBench").map((r) => authors(skill, r)),
    receipt.claims?.length > 0 && claimed(skill, receipt),
  ].filter(Boolean);
  if (!slips.length) {
    slips.push(h("section", { class: "slip blank" }, h("h3", {}, "No test results yet"), h("p", {}, "Neither the author nor SkillsBench has published a comparison with and without this skill.")));
  }
  return h("div", { class: "slips" }, slips, usage(skill, receipt));
}

// Safety ----------------------------------------------------------------------------------

export function safety(skill, receipt) {
  const risky = Object.values(receipt.audit ?? {}).some((level) => /high|critical/.test(level));
  const scans = Object.entries(receipt.audit ?? {}).map(([who, level]) => `${who}: ${level.replace(/^(low|medium|high|critical)$/, "$1 risk")}`);
  const lines = [
    vouched(skill),
    receipt.scripts === 0 && "It is instructions only. There are no programs in its folder.",
    receipt.scripts > 0 && `It comes with ${plural(receipt.scripts, "program")} that Claude may run on your computer.`,
    scans.length > 0 && `Security scans listed on skills.sh: ${scans.join(", ")}.`,
    skill.license && skill.license !== "NOASSERTION" ? `License: ${skill.license}.` : "GitHub finds no standard license for it, so check before using it at work.",
  ].filter(Boolean);
  return h("section", { class: `plain${risky ? " risky" : ""}` },
    h("h3", {}, "Is it safe?"),
    risky && h("p", { class: "warn" }, "A security scan rated this skill high risk."),
    h("ul", {}, lines.map((line) => h("li", {}, line))),
    h("p", {}, "I cannot promise that any skill is safe. A skill can tell Claude to read files, run commands or contact websites, so ", out(source(skill, receipt).file, "read this one"), " before you install it."),
  );
}

// Installing ------------------------------------------------------------------------------

const MARKETS = {
  official: { name: "claude-plugins-official" },
  knowledge: { name: "knowledge-work-plugins", repo: "anthropics/knowledge-work-plugins" },
  skills: { name: "anthropic-agent-skills", repo: "anthropics/skills" },
};

const command = (text) => h("div", { class: "command" }, h("code", {}, text), copyButton(text));

export function install(skill, receipt) {
  const market = MARKETS[receipt.plugin?.market];
  const { folder } = source(skill, receipt);
  const byFolder = `npx skills add ${folder} -a claude-code`;
  const home = `.claude/skills/${skill.slug}`;
  return h("section", { class: "plain" },
    h("h3", {}, "Install it"),
    market && [
      h("p", {}, "Type this in Claude Code:"),
      market.repo && command(`/plugin marketplace add ${market.repo}`),
      command(`/plugin install ${receipt.plugin.name}@${market.name}`),
      receipt.shelf > 1 && h("p", { class: "fine" }, `This installs the whole “${receipt.plugin.title}” plugin, which includes this skill.`),
    ],
    h("p", {}, market ? "Or get only this skill, from a terminal:" : "Run this in a terminal, inside your project folder:"),
    command(byFolder),
    h("p", { class: "fine" }, "Needs Node.js 22.20 or newer. Add -g to have the skill in every project."),
    h("details", {}, h("summary", {}, "Without a terminal"),
      h("p", {}, "Download ", out(folder, "its folder"), ` from GitHub and save it as ${home} in your user folder.`)),
    h("p", {}, "Then ask Claude for the job as usual. It picks up the skill when it fits. In Claude Code you can also type ", h("code", {}, `/${market ? `${receipt.plugin.name}:` : ""}${skill.slug}`), "."),
  );
}

// The whole receipt -----------------------------------------------------------------------

/** Some descriptions run to a page. They must not push the evidence out of sight. */
function longText(text) {
  const about = h("p", { class: "about" }, text);
  if (text.length < 460) return about;
  about.classList.add("cut");
  const more = h("button", { type: "button", class: "more", onclick: () => { about.classList.remove("cut"); more.remove(); } }, "Show the full description");
  return [about, more];
}

export function sheet(skill, receipt) {
  const { file } = source(skill, receipt);
  return h("article", { class: "sheet" },
    h("header", {},
      h("h2", { tabindex: "-1" }, skill.name),
      h("p", { class: "by" }, `By ${skill.publisher}`, badge(skill)),
      longText(receipt.about),
      h("p", { class: "links" }, out(file, "Read it on GitHub"), h("span", {}, `Updated ${day(skill.pushed)}`)),
    ),
    proof(skill, receipt),
    receipt.prompts?.length > 0 && h("section", { class: "plain" }, h("h3", {}, "What people ask it for"), h("p", { class: "fine" }, "From the author’s own test requests."), receipt.prompts.map((text) => h("blockquote", {}, text))),
    install(skill, receipt),
    safety(skill, receipt),
  );
}

export const TOPICS = {
  web: "Websites", design: "Design", mobile: "Mobile apps", games: "Games", backend: "Servers and APIs", data: "Data",
  ai: "AI and agents", cloud: "Cloud and deployment", testing: "Testing and review", security: "Security", workflow: "Coding habits",
  docs: "Documents and slides", writing: "Writing", marketing: "Marketing", sales: "Sales and support", business: "Business",
  finance: "Money and accounting", legal: "Legal", science: "Science", learning: "Learning", media: "Images, video, sound",
  productivity: "Everyday life", hardware: "Hardware and 3D", code: "Programming languages",
};
