"""The language model in numpy. tests/site.test.mjs holds the JavaScript one to the same file."""

import json
from pathlib import Path

import numpy as np
import pytest

from skill_receipts.embed import Encoder, Memory, from_bytes, to_bytes
from skill_receipts.store import Store

HERE = Path(__file__).parent


@pytest.fixture(scope="module")
def encoder():
    return Encoder(HERE.parent / "site" / "model")


def test_same_vectors_as_in_the_shared_file(encoder):
    cases = json.loads((HERE / "vectors.json").read_text(encoding="utf-8"))
    vectors = encoder.encode([case["text"] for case in cases])
    for case, vector in zip(cases, vectors):
        assert encoder.pieces(case["text"]) == case["pieces"]
        assert np.abs(vector - from_bytes(np.array(case["vector"]))).max() < 0.003


def test_batches_do_not_change_a_vector(encoder):
    texts = ["short", "a much longer text about building levels for a game with an open world"]
    together = encoder.encode(texts)
    for text, vector in zip(texts, together):
        assert encoder.encode([text])[0] @ vector > 0.99999


def test_meaning_beats_shared_words(encoder):
    asked = encoder.encode([encoder.before_question + "my essay sounds like a robot wrote it"])[0]
    human, robot = encoder.encode(["humanizer: Make AI-generated writing read naturally.", "robot arm: Control a robot arm."])
    assert asked @ human > asked @ robot


def test_bytes_keep_the_vector(encoder):
    vectors = encoder.encode(["one text", "another one"])
    assert np.abs(from_bytes(to_bytes(vectors)) - vectors).max() < 0.002


def test_each_text_goes_through_the_model_once(tmp_path):
    class Stub:
        id, before_question = "stub", "asked: "
        seen: list[str] = []

        def encode(self, texts):
            self.seen += texts
            return np.full((len(texts), 4), 0.1, np.float32)

    store, stub = Store(tmp_path / "s.sqlite"), Stub()
    first = Memory(store, stub)
    assert first.skills(["a", "b", "a"]).shape == (3, 4)
    first.questions(["a"])
    assert sorted(stub.seen) == ["a", "asked: a", "b"]

    later = Memory(store, stub)
    later.skills(["b", "c"])
    assert stub.seen[3:] == ["c"]
    later.forget_unused()
    assert len(store.vectors()) == 2
    store.close()
