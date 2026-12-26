# Skill Receipts

Describe a problem in your own words and get a Claude skill for it, with the evidence that it works.

**[Open the site](https://joeyhlu.github.io/skill-receipts/)** or **[download the Windows app](https://github.com/joeyhlu/skill-receipts/releases/latest)**

![The request “tunr my notes into slides for tomorow” is answered with Anthropic’s pptx skill. Its receipt shows an independent test: agents finished 30% of runs without the skill and 45% with it.](.github/screenshot.png)

A [skill](https://code.claude.com/docs/en/skills) is a folder of instructions that teaches Claude to do one kind of job well. This project’s scraper found 188,000 of them on GitHub. Nearly a third are copies, and hardly any say whether they help. So it answers two questions: which one fits your problem, and what shows that it works?

## What you get

- **A chat that picks skills.** Type "i need a skil lfor web dev" or "my game is not being so open". It forgives typos, says how it understood you, and answers with a skill and two alternatives. You can go on with "is it safe?", "compare them", "for unity" or "verified makers only".
- **A receipt for every skill.** Who made it, who uses it, and how Claude did with and without it.
- **Search and topics**, with filters for verified makers and for skills with test results.

Everything runs on your device. There is no account and no server, and what you type is not sent anywhere.

## What counts as evidence

| On the receipt | Where it comes from | How far to trust it |
| --- | --- | --- |
| Independent test | [SkillsBench](https://www.skillsbench.ai) gave AI agents the same tasks with and without the skill | The best there is, but it covers few skills |
| The author's own test | `benchmark.json` files that authors publish next to their skills | A good sign. The tests are small, and authors rarely publish bad ones |
| The author's words | Sentences with numbers, quoted from the README | Unchecked |
| Who uses it | Installs from Anthropic's marketplace and skills.sh, GitHub stars | Shows interest, not results |

When a test shows no gain, or a loss, the receipt says so.

"Verified" is about who made a skill: Anthropic, a plugin in Anthropic's official marketplace, an organization whose website GitHub has verified, or an official source on skills.sh. It does not promise that a skill is good or safe.

**Nobody checks these skills for malware.** The catalog leaves out repositories that say they hold malicious skills, leaked prompts, jailbreaks or adult material, plain copies of other people's work, and unverified repositories less than a month old. That does not catch everything, so read a skill before you install it.

## How it works

1. **Scan.** The scraper collects repositories from Anthropic's plugin marketplaces, the [skills.sh](https://www.skills.sh) directory and GitHub searches for some 120 subjects. It then reads their skill files, test results and READMEs. It keeps to robots.txt and rate limits, reads GitHub only through its API, and downloads a file once.
2. **Build.** It drops templates and unusable files, folds copies into their originals, attaches the evidence, and keeps the skills worth listing: those with a trustworthy maker, evidence or many users, and the best ones for each of 667 situations that people often describe.
3. **Search.** A small language model ([mdbr-leaf-ir](https://huggingface.co/MongoDB/mdbr-leaf-ir), 18 MB) turns your request into numbers and compares it with every skill and every known need. It is a transformer written in plain JavaScript, so it runs in the page. Shared words, the maker and the evidence count too.

The first two steps also run [on GitHub](.github/workflows/scan.yml) four times a day, a portion at a time. A new catalog goes on the site only if it is not much smaller than the old one and the chat still passes its test. GitHub stops the schedule when a repository has been quiet for 60 days. Then somebody has to switch it on again under **Actions**.

## How often the chat is right

On the 100 everyday requests it is tuned on, the first suggestion passes an automatic check 98 times. That says little about new ones, so there was a harder test. One AI model that knew nothing about the project wrote 100 requests and was told to avoid the obvious ones. Another judged the answers, strictly, by the names and descriptions of the skills.

| | Requests | First suggestion fits | One of the three fits |
| --- | --- | --- | --- |
| All | 100 | 49 | 64 |
| The chat was sure | 70 | 45 | 52 |
| The chat said it was not sure | 30 | 4 | 12 |

When it is not sure, it says so and offers other ways to read the request.

## Run it yourself

You need Python 3.11 or newer, and the [GitHub CLI](https://cli.github.com) signed in, or a `GITHUB_TOKEN` with no scopes.

```sh
pip install -e .
skill-receipts scan     # an hour or two the first time, minutes after that
skill-receipts build    # writes site/data, half an hour the first time
skill-receipts serve    # opens the site on http://127.0.0.1:8765
```

To skip the scan, unpack `data.zip` from the [data release](https://github.com/joeyhlu/skill-receipts/releases/tag/data) into `site/data`.

The crawl store takes about 4 GB. It remembers every file by its hash, so later scans read only what changed.

Tests: `pip install -e .[dev]`, then `python -m pytest` and `node --test tests/site.test.mjs`. To see how well the chat answers the 100 questions it is tuned on: `node tests/judge.mjs --show`.

The Windows app is the same site in its own window. To build it: `pip install -e .[desktop,dev]`, `pyinstaller packaging/app.spec`, then `packaging/installer.iss` with [Inno Setup](https://jrsoftware.org/isinfo.php).

| Folder | What is in it |
| --- | --- |
| `src/skill_receipts/` | The scraper, the catalog builder and the Windows app |
| `src/skill_receipts/data/situations.json` | What people say, what they mean, and what would help |
| `site/` | The site: plain HTML, CSS and JavaScript, no build step |
| `site/model/` | The language model and its license |
| `.github/workflows/` | Tests, the scheduled scan, the site, the Windows release |

## Limits

- The chat matches requests to skills. It cannot reason about your project, and it can misread you.
- It works best in English.
- Test results come from different tasks, agents and dates, so do not compare percentages between two skills.
- The Windows app is not signed, so Windows SmartScreen warns about it. The installer is built by [GitHub Actions](.github/workflows/release.yml) from the code in this repository, and `gh attestation verify` proves it.

## If something is wrong

If a skill is yours and you want it out of the catalog, or a listing is wrong, [open an issue](https://github.com/joeyhlu/skill-receipts/issues). To make the chat understand a new kind of request, add a line to `situations.json`.

## Credits

Test data from [SkillsBench](https://huggingface.co/datasets/benchflow/skillsbench-leaderboard) (Apache-2.0, [paper](https://arxiv.org/abs/2602.12670)). Install counts and security scans from [skills.sh](https://www.skills.sh) and [Anthropic's public marketplace data](https://github.com/anthropics/claude-plugins-official). Language model by MongoDB (Apache-2.0). Fonts: Bricolage Grotesque and Spline Sans (OFL).

The skills belong to their authors. This project links to them and quotes their descriptions. It is not connected to Anthropic.

The code is under the [MIT License](LICENSE).
