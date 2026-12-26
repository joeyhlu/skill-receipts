"""Finds the skills that people's requests would lead to, however little known they are.

The one good skill about open game worlds may sit in a repository with 37 stars. Rules
about popularity alone would leave that request without an answer. So each phrase of the
known situations is looked up in the whole crawl, scored the way site/js/search.js scores
the listed skills. The language model takes a while for 100,000 skills, so a shortlist
found by words comes first. It costs about one good find in fifty.
"""

from __future__ import annotations

import re
import unicodedata

import numpy as np

from .embed import from_bytes, scaled

# As WEIGHTS in site/js/search.js, for a situation that is certain. Only PRIOR differs: here
# it stays low and even, since this decides which skills get a place and fit should come first.
WORDS, MEANING, NEED_WORDS, NEED_MEANING, LEAN, PRIOR = 0.3, 1.0, 0.3, 0.8, 0.2, 0.35
LATER, ASTRAY = 0.04, 0.6
K1, B, NAME_WEIGHT = 1.2, 0.5, 3


def stem(word: str) -> str:
    """The same rough stems as in site/js/text.js. tests/words.json checks both."""
    if len(word) < 4 or re.search(r"\d", word) or word in ("news", "canvas", "windows"):
        return word
    w = word
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif re.search(r"[^su]s$", w) and not w.endswith("is"):
        w = w[:-1]
    w = re.sub(r"(is|iz)ations?$", r"\1", w)
    if len(w) > 7:
        w = re.sub(r"[ai]ble$", "", w)
    bare = re.sub(r"(ing|ed)$", "", w)
    if bare != w and len(bare) >= 3 and re.search(r"[aeiouy]", bare):
        w = bare[:-1] if re.search(r"([bdfgmnprt])\1$", bare) else bare
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return re.sub(r"is$", "iz", w)


def words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFD", text.lower()) if not text.isascii() else text.lower()
    plain = re.sub(r"['’\u0300-\u036f]", "", plain.replace("c++", "cpp").replace("c#", "csharp"))
    return re.findall(r"[a-z0-9]+", plain)


class Shelf:
    """Skills that can be looked up by the words in them."""

    def __init__(self, names: list[str], texts: list[str], priors: list[float], sought: list[str]):
        """``sought`` holds everything that will be looked up; other words are not indexed."""
        self.priors = np.array(priors, np.float32)
        stems = {stem(w) for text in sought for w in words(text)}
        holders = {key: ([], []) for key in stems}
        keys: dict[str, str | None] = {}

        def key_of(word: str) -> str | None:
            if word not in keys:
                key = stem(word)
                keys[word] = key if key in stems else None
            return keys[word]

        lengths = np.zeros(len(names), np.float32)
        for at, (name, text) in enumerate(zip(names, texts)):
            found = words(text)
            lengths[at] = len(found)
            weights: dict[str, int] = {}
            for word in found:
                if key := key_of(word):
                    weights[key] = weights.get(key, 0) + 1
            for word in words(name):
                if key := key_of(word):
                    weights[key] = weights.get(key, 0) + NAME_WEIGHT
            for key, weight in weights.items():
                holders[key][0].append(at)
                holders[key][1].append(weight)
        self.holders = {k: (np.array(a, np.int64), np.array(w, np.float32)) for k, (a, w) in holders.items()}
        self.norms = K1 * (1 - B + B * lengths / max(lengths.mean(), 1))

    def by_words(self, text: str) -> np.ndarray:
        """BM25, scaled so that 1 means every word is well matched."""
        scores = np.zeros(len(self.norms), np.float32)
        possible = 0.0
        for key in {stem(w) for w in words(text)}:
            at, weight = self.holders[key]
            idf = np.log(1 + (len(scores) - len(at) + 0.5) / (len(at) + 0.5))
            possible += idf * (K1 + 1)
            scores[at] += idf * weight * (K1 + 1) / (weight + self.norms[at])
        return scores / possible if possible else scores

    def shortlist(self, texts: list[str], each: int = 80) -> np.ndarray:
        """The positions of the skills that share most with any of the texts."""
        return _tops((self.by_words(text) + PRIOR * self.priors for text in texts), each)


def best(shelf: Shelf, vectors: np.ndarray, situations: list[dict], subjects: list[str], meaning: dict) -> np.ndarray:
    """The positions of the skills to list: the four best for every phrase, need and subject.

    ``vectors`` has a row of bytes for each skill, zeros if it is not on the shortlist.
    ``meaning`` holds the vector of every text looked up, as bytes too.
    """
    rows = from_bytes(vectors)

    def like(text: str) -> np.ndarray:
        return scaled(rows @ from_bytes(meaning[text]))

    def scores():
        for situation in situations:
            finds = situation["find"]
            needs = np.stack(
                [NEED_WORDS * shelf.by_words(text) + NEED_MEANING * like(text) + PRIOR * shelf.priors for text in finds]
            )
            yield from needs
            aims = from_bytes(np.stack([meaning[text] for text in finds]))
            for phrase in situation["says"]:
                # Of several needs, the one closest to what was said counts most.
                near = scaled(aims @ from_bytes(meaning[phrase]))
                lost = LATER * (np.arange(len(finds)) > 0) + ASTRAY * min(1, near.max()) * (near.max() - near)
                need = np.max(needs - lost[:, None], axis=0)
                yield need + (1 - LEAN) * (WORDS * shelf.by_words(phrase) + MEANING * like(phrase))
        for subject in subjects:
            yield WORDS * shelf.by_words(subject) + MEANING * like(subject) + PRIOR * shelf.priors

    return _tops(scores(), 4)


def _tops(many_scores, each: int) -> np.ndarray:
    chosen: set[int] = set()
    for scores in many_scores:
        if len(scores) <= each:
            return np.arange(len(scores))
        chosen.update(np.argpartition(-scores, each)[:each].tolist())
    return np.array(sorted(chosen), int)
