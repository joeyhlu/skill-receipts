// "How it works": what the labels mean, and what they do not.

import { day, full, h } from "./dom.js";

export function how(facts) {
  const part = (title, ...kids) => h("section", {}, h("h3", {}, title), kids);
  const p = (...kids) => h("p", {}, ...kids);
  const terms = (rows) => h("dl", { class: "terms" }, rows.map(([name, about, paper]) => h("div", { class: paper ?? "" }, h("dt", {}, name), h("dd", {}, about))));
  return h("article", { class: "how" },
    h("h2", { tabindex: "-1" }, "How it works"),
    part("Where the skills come from",
      p(`A scraper reads public skill files on GitHub. It starts from Anthropic’s marketplaces, the skills.sh directory and GitHub searches. The last scan, on ${day(facts.built)}, read ${full(facts.repositories)} repositories and found ${full(facts.found)} usable skills.`),
      p(`Most of those are copies or have nobody vouching for them. ${full(facts.listed)} are listed here: skills from verified makers, skills with test results, skills many people use, and the closest ones for each job that people often describe.`),
      p("Some repositories are left out: collections of malicious skills, leaked prompts, jailbreaks, adult material, plain copies of other people’s work, and unverified ones less than a month old. This goes by their age and by what they say about themselves, so it does not catch everything."),
    ),
    part("Does it work?",
      p("Each kind of evidence has its own paper."),
      terms([
        ["Independent test", `SkillsBench, a public benchmark, gave AI agents the same tasks with and without a skill and counted how many they finished. ${full(facts.independent)} skills have this.`, "white"],
        ["The author’s own test", `The author ran Claude with and without the skill and published the results. ${full(facts.tested - facts.independent)} skills have this. Most of these tests are small, and authors rarely publish bad ones.`, "canary"],
        ["Who uses it", "Installs and stars. They show interest, not results.", "pink"],
      ]),
      p("When a test shows no gain, or a loss, the receipt says so."),
    ),
    part("Who made it?",
      terms([
        ["Made by Anthropic", "It comes from one of Anthropic’s own repositories."],
        ["Official marketplace", "Someone else made it, and Anthropic lists it in its official marketplace."],
        ["Verified maker", "GitHub has verified the organization’s website, or skills.sh lists it as an official source."],
        ["Screened", "It is in Anthropic’s community marketplace, which scans submissions for security problems."],
        ["Unverified maker", "Nobody has confirmed who made it."],
      ]),
      p("Verified is about identity. It does not promise that a skill is good or safe."),
    ),
    part("Before you install",
      p("A skill is a set of instructions that Claude follows, sometimes with programs it can run. Nobody here checks skills for malware. Open the skill on GitHub and read it first, above all when the maker is not verified."),
    ),
    part("The chat",
      p("The chat picks skills. It does not write its own answers. A small language model compares the meaning of your request with every skill in the catalog, and with a list of situations people often describe. It can misread you, so it says how it understood the request, and when it is not sure."),
      p("In a test with 100 unusual requests it had not seen before, the first suggestion fit 49 of them, and one of the three fit 64. When the chat was sure, that was 45 and 52 of 70. Common requests go better."),
      p("The model runs on your device, and what you type is not sent anywhere. The first visit downloads about 26 MB for it."),
    ),
    part("Who runs this",
      p("Skill Receipts is a free, open-source project and is not connected to Anthropic. The ", h("a", { href: "https://github.com/joeyhlu/skill-receipts", target: "_blank", rel: "noopener" }, "code and the scraper are on GitHub"), ". If a listing is wrong, open an issue there."),
      p("The language model is ", h("a", { href: "https://huggingface.co/MongoDB/mdbr-leaf-ir", target: "_blank", rel: "noopener" }, "mdbr-leaf-ir"), " by MongoDB (Apache-2.0). Test data from ", h("a", { href: "https://www.skillsbench.ai", target: "_blank", rel: "noopener" }, "SkillsBench"), " (Apache-2.0). Install counts and security scans from ", h("a", { href: "https://www.skills.sh", target: "_blank", rel: "noopener" }, "skills.sh"), ` and Anthropic’s public marketplace data${facts.installs_as_of ? `, as of ${day(facts.installs_as_of)}` : ""}.`),
    ),
  );
}
