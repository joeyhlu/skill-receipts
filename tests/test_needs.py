import json
from pathlib import Path

import numpy as np

from skill_receipts import needs
from skill_receipts.embed import to_bytes


def test_stems_match_the_shared_file():
    for word, stem in json.loads((Path(__file__).parent / "words.json").read_text(encoding="utf-8")):
        assert needs.stem(word) == stem


def shelf():
    names = ["open-world", "puzzle-maker", "invoice", "tax-form", "chess", "recipes"]
    texts = ["Build an open game world.", "Make puzzle games.", "Send an invoice.", "Fill in tax forms.", "Play chess.", "Cook dinner."]
    return needs.Shelf(names, texts, [0.1] * 6, ["open world game", "game feels closed", "invoice", "games"])


def test_words_in_a_name_count_more():
    scores = shelf().by_words("open world")
    assert scores.argmax() == 0 and scores[0] > 0.6
    assert not scores[2:].any()


def test_finds_by_meaning_what_shares_no_word():
    sets = shelf()
    directions = np.eye(8, dtype=np.float32)
    vectors = to_bytes(directions[:6] * 0.44)  # each skill points its own way
    meaning = {text: to_bytes(directions[4] * 0.44) for text in ("open world game", "game feels closed")}
    vectors[4] = 127  # "chess" shares a direction with everything said
    meaning = {text: np.full(8, 127, np.int8) for text in meaning}
    situation = {"find": ["open world game"], "says": ["game feels closed"]}
    chosen = needs.best(sets, vectors, [situation], [], meaning)
    assert {0, 4} <= set(chosen.tolist())
    assert len(chosen) < 6


def test_shortlist_takes_the_best_by_words():
    assert 2 in shelf().shortlist(["invoice"], each=1)
