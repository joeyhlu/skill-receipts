"""Files every skill under one topic, or two when it sits between them.

A small classifier learns from three kinds of examples: skills filed by hand
(``data/topics.json``), skills whose keywords leave little doubt, and the phrases of the
known situations. Filing by hand also settles those skills for good, so a skill in the
wrong place is fixed by adding it to that file. Two topics are written "design web".
"""

from __future__ import annotations

import json
import re
from collections import Counter
from importlib.resources import files

import numpy as np

from .embed import from_bytes

HINTS = {
    "web": r"react(?! native)|next\.?js|vue|nuxt|svelte|astro|tailwind|html|css|front-?end|web ?(?:site|app|page|dev)s?|"
    r"webflow|wordpress|browser extension|shadcn|core web vitals|wcag|accessibility",
    "design": r"ui/?ux|ux|ui design|figma|design (?:system|token)s?|typography|color palette|wireframes?|mockups?|"
    r"visual design|heuristic evaluation|usability",
    "mobile": r"swiftui|swift|ios|iphone|ipados|macos|xcode|android|jetpack compose|react native|expo|flutter|capacitor|"
    r"app store|mobile apps?",
    "games": r"godot|unity|unreal|roblox|phaser|pygame|game(?:s|play|dev)?|minecraft|sprites?|tilemaps?|npcs?|"
    r"player characters?|dungeons?",
    "backend": r"rest apis?|graphql|grpc|openapi|webhooks?|fastapi|django|flask|rails|laravel|spring boot|express|nestjs|"
    r"microservices?|back-?end|oauth|authentication|sso|identity ?server|stripe|payments?|checkout",
    "data": r"sql|postgres(?:ql)?|mysql|mongodb|bigquery|snowflake|databricks|dbt|airflow|etl|"
    r"data (?:pipeline|warehouse|analysis|quality|model(?:l)?ing)s?|pandas|spark|analytics|dashboards?|charts?|"
    r"scrap(?:e|er|ing)|redis|clickhouse",
    "ai": r"llms?|mcp|agents?|subagents?|prompts?|rag|embeddings?|fine-?tun(?:e|ing)|pytorch|hugging ?face|"
    r"machine learning|langchain|langgraph|claude code|claude\.md|skill\.md|model training|inference|openai|anthropic",
    "cloud": r"aws|azure|gcp|google cloud|cloudflare|vercel|netlify|terraform|pulumi|kubernetes|k8s|helm|docker|containers?|"
    r"ci/cd|github actions|deploy(?:s|ment|ing)?|observability|prometheus|grafana|datadog|incident|serverless|lambda|devops|sre",
    "testing": r"tests?|testing|tdd|pytest|jest|vitest|playwright|cypress|selenium|e2e|coverage|code review|"
    r"review(?:s|ing)? (?:code|prs?|pull requests?)|qa|lint(?:er|ing)?",
    "security": r"security|vulnerabilit(?:y|ies)|pentest(?:ing)?|penetration|exploit|owasp|threat model(?:s|ing)?|"
    r"secrets? scan(?:ning)?|malware|forensics?|cve|sast|siem|solidity|smart contracts?|defi|zero trust",
    "workflow": r"git|commits?|worktrees?|branch(?:es)?|refactor(?:s|ing)?|debug(?:s|ging)?|root cause|implementation plans?|"
    r"specs?|tech(?:nical)? debt|codebase|legacy code|migrat(?:e|ion|ing)|changelog|architecture decision",
    "docs": r"pdfs?|docx|word documents?|pptx?|powerpoint|slides?|presentations?|slide decks?|xlsx?|excel|spreadsheets?|"
    r"google (?:docs|sheets|slides)",
    "writing": r"essays?|articles?|blog posts?|proofread(?:ing)?|copy-?edit(?:ing)?|humaniz(?:e|er|ing)|prose|fiction|novels?|"
    r"stor(?:y|ies|ytelling)|screenplays?|translat(?:e|ion|ing)|locali[sz]ation|readme|documentation|technical writing",
    "marketing": r"seo|ads?|advertis(?:ing|ement)|campaigns?|marketing|social media|linkedin|instagram|tiktok|twitter|"
    r"newsletters?|landing pages?|conversion|copywriting|brand(?:ing)?|influencers?|backlinks?|keywords?|growth",
    "sales": r"sales|crm|hubspot|salesforce|leads?|prospect(?:s|ing)?|cold emails?|outreach|outbound|customer support|"
    r"help ?desk|tickets?|zendesk|shopify|e-?commerce|amazon (?:seller|listing)s?",
    "business": r"product manage(?:r|ment)|prds?|roadmaps?|user stories|okrs?|stakeholders?|competitive|competitors?|"
    r"market research|startups?|business (?:model|plan|strategy)|pitch|hiring|recruit(?:ing|ment)|interviews?|jira|linear|"
    r"project manage(?:r|ment)|supply chain|manufacturing|user research",
    "finance": r"financial|finance|accounting|bookkeeping|invoices?|tax(?:es)?|dcf|valuation|equity|portfolio|stocks?|trading|"
    r"earnings|budget(?:s|ing)?|bonds?|reconcil(?:e|iation)|hedge",
    "legal": r"legal|contracts?(?! test)|nda|lawyers?|attorneys?|litigation|gdpr|hipaa|soc ?2|compliance|"
    r"regulat(?:ory|ion|ions)|patents?|trademarks?|privacy policy|case law|statutes?",
    "science": r"bioinformatics|genom(?:e|ics)|protein|chemistry|molecul(?:e|ar|es)|clinical|literature review|pubmed|arxiv|"
    r"academic|research papers?|citations?|latex|statistic(?:s|al)|hypothesis|physics|astronomy|mathematic(?:s|al)|"
    r"theorems?|medical",
    "learning": r"tutor(?:ing)?|students?|teachers?|lessons?|lesson plans?|curriculum|quiz(?:zes)?|flashcards?|exams?|homework|"
    r"course(?:s|work)?|classroom|teach(?:es|ing)?|spaced repetition",
    "media": r"images?|videos?|audio|podcasts?|ffmpeg|remotion|subtitles?|thumbnails?|illustrations?|posters?|logos?|music|"
    r"songs?|lyrics|text-to-speech|tts|transcri(?:be|ption)|voice-?overs?|diagrams?|mermaid|excalidraw|photos?|gifs?|animation",
    "productivity": r"calendar|inbox|gmail|e-?mail triage|obsidian|notion|notes?|to-?dos?|habits?|meeting (?:notes|minutes)|slack|"
    r"recipes?|meals?|workouts?|fitness|travel|trips?|itinerar(?:y|ies)|flights?|resumes?|cv|cover letters?|job search|"
    r"personal|weather|restaurants?",
    "hardware": r"arduino|esp32|raspberry pi|firmware|embedded|pcb|kicad|microcontrollers?|robot(?:s|ics)?|ros ?2?|cad|openscad|"
    r"3d print(?:er|ing)?|blender|solidworks|iot|home assistant|smart home|fpga|verilog|gpio",
    "code": r"python|typescript|javascript|golang|rust|c\+\+|cpp|c#|csharp|\.net|java|kotlin|scala|elixir|ruby|php|haskell|zig|"
    r"perl|lua|clojure|bash|shell scripts?|compiler|abap|cobol|fortran|delphi",
}
HINTS = {topic: re.compile(rf"(?<![\w-])(?:{words})(?![\w-])", re.I) for topic, words in HINTS.items()}

EXAMPLES = 100  # keyword examples to learn from, per topic
BY_HAND, BY_KEYWORD, BY_PHRASE = 4.0, 1.0, 0.5  # how much each kind of example counts
RIDGE = 2.0  # how strongly to prefer a simple rule over fitting every example
CLOSE = 0.72  # a second topic is named if it scores at least this share of the first


def hint(slug: str, description: str) -> tuple[str | None, int]:
    """The topic its keywords point to, and by how many. Words in the name count triple."""
    name = re.sub(r"[-_.]+", " ", slug)
    scores = Counter()
    for topic, pattern in HINTS.items():
        scores[topic] = len(_distinct(pattern, description[:260])) + 3 * len(_distinct(pattern, name))
    (first, most), (_, next_most) = scores.most_common(2)
    return (first, most - next_most) if most else (None, 0)


def _distinct(pattern: re.Pattern, text: str) -> set[str]:
    return {found.lower() for found in pattern.findall(text)}


def assign(
    skills, texts: list[str], vectors: np.ndarray, situations: list[dict], meaning: dict
) -> list[tuple[str, str | None]]:
    """(topic, second topic or None) for each skill. ``texts`` and ``vectors`` describe each one,
    ``meaning`` has the vectors of all that is said in the situations."""
    by_hand = json.loads(files("skill_receipts").joinpath("data/topics.json").read_text(encoding="utf-8"))
    by_hand = {skill_id.lower(): topic.split() for skill_id, topic in by_hand.items()}
    sure = [by_hand.get(s.id.lower()) for s in skills]

    examples: list[tuple[str, np.ndarray, str, float]] = []
    taken = Counter()
    for skill, text, vector, topic in zip(skills, texts, vectors, sure):
        if topic:
            examples.append((text, vector, topic[0], BY_HAND))
            continue
        topic, margin = hint(skill.slug, skill.description)
        if margin >= 3 and taken[topic] < EXAMPLES:
            taken[topic] += 1
            examples.append((text, vector, topic, BY_KEYWORD))
    for situation in situations:
        examples += [(need, meaning[need], situation["cat"], BY_HAND) for need in situation["find"]]
        examples += [(phrase, meaning[phrase], situation["cat"], BY_PHRASE) for phrase in situation["says"]]

    names = sorted({topic for *_, topic, _ in examples})
    counts = Counter(word for text, *_ in examples for word in _words(text))
    vocabulary = {word: n for n, word in enumerate(sorted(w for w, c in counts.items() if c >= 3))}
    known = _features([text for text, *_ in examples], np.array([row for _, row, *_ in examples]), vocabulary, counts)
    # Weighted ridge regression, solved over the examples because they are fewer than the words.
    pull = known @ known.T
    pull[np.diag_indices(len(pull))] += RIDGE / np.array([weight for *_, weight in examples], np.float32)
    target = np.eye(len(names), dtype=np.float32)[[names.index(topic) for *_, topic, _ in examples]]
    rule = known.T @ np.linalg.solve(pull, target)

    scores = _features(texts, vectors, vocabulary, counts) @ rule
    out = []
    for row, topic in zip(scores, sure):
        if topic:
            out.append((topic[0], topic[1] if len(topic) > 1 else None))
            continue
        first, second = np.argsort(-row)[:2]
        out.append((names[first], names[second] if row[second] >= CLOSE * row[first] > 0 else None))
    return out


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z][a-z0-9+#]+", text.lower()))


def _features(texts: list[str], vectors: np.ndarray, vocabulary: dict[str, int], counts: Counter) -> np.ndarray:
    """What a text means and which words it uses, side by side."""
    words = np.zeros((len(texts), len(vocabulary)), np.float32)
    for row, text in enumerate(texts):
        for word in _words(text) & vocabulary.keys():
            words[row, vocabulary[word]] = 1 / np.log1p(counts[word])
    words /= np.linalg.norm(words, axis=1, keepdims=True) + 1e-6
    return np.hstack([from_bytes(vectors), words, np.full((len(texts), 1), 0.5, np.float32)])
