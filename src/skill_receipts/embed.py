"""Turns text into vectors with a small language model, the same one the page runs.

The model is MongoDB's mdbr-leaf-ir (Apache-2.0), a transformer of six layers, made
smaller by ``tools/shrink_model.py`` and kept in ``site/model``. Running it takes nothing
but numpy. ``site/js/embed.js`` is the same program in JavaScript, and
``tests/vectors.json`` holds both to one output.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from pathlib import Path

import numpy as np

from .store import Store

WORD = re.compile(r"[a-z0-9]+|[^\sa-z0-9]")

# GELU, looked up instead of computed. Above 8 it is the number itself, below -8 it is 0.
STEPS = 512
GELU = np.array([x * (1 + math.erf(x / math.sqrt(2))) / 2 for x in np.arange(-8, 8 + 1 / STEPS, 1 / STEPS)], np.float32)

# Vectors are kept as bytes. No number in them comes near 0.45, so this uses most of a byte.
# As STEP in site/js/search.js.
STEP = 0.45 / 127


class Encoder:
    def __init__(self, folder: Path):
        about = json.loads((folder / "model.json").read_text(encoding="utf-8"))
        raw = (folder / "weights.bin").read_bytes()
        self.id, self.dims, self.width = about["id"], about["dims"], about["width"]
        self.heads, self.layers, self.positions = about["heads"], about["layers"], about["positions"]
        self.before_question = about["query"]
        self.ids = {piece: n for n, piece in enumerate(about["pieces"])}
        self._w = {name: _unpack(tensor, raw, about["group"]) for name, tensor in about["tensors"].items()}

    def pieces(self, text: str) -> list[int]:
        """Numbers of the word pieces of a text, between a start and an end mark."""
        text = text.lower()
        if not text.isascii():
            text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
        ids: list[int] = []
        for word in WORD.findall(text):
            ids += self._split(word)
        return [self.ids["[CLS]"], *ids[: self.positions - 2], self.ids["[SEP]"]]

    def _split(self, word: str) -> list[int]:
        """Repeatedly takes the longest piece in the vocabulary."""
        out, start = [], 0
        while start < len(word):
            for end in range(len(word), start, -1):
                piece = self.ids.get(("##" if start else "") + word[start:end])
                if piece is not None:
                    out.append(piece)
                    start = end
                    break
            else:
                return [self.ids["[UNK]"]]
        return out

    def encode(self, texts: list[str], batch: int = 32) -> np.ndarray:
        """Unit vectors, one row per text."""
        ids = [self.pieces(text) for text in texts]
        out = np.zeros((len(ids), self.dims), np.float32)
        order = sorted(range(len(ids)), key=lambda n: len(ids[n]))
        for start in range(0, len(order), batch):
            rows = order[start : start + batch]
            table = np.zeros((len(rows), len(ids[rows[-1]])), np.int64)
            for row, n in enumerate(rows):
                table[row, : len(ids[n])] = ids[n]
            out[rows] = self._run(table)
        return out

    def _run(self, ids: np.ndarray) -> np.ndarray:
        texts, length = ids.shape
        used = ids != 0
        unseen = np.where(used, 0, -1e9).astype(np.float32)[:, None, None, :]
        x = (self._w["words"][ids] + self._w["positions"][:length]).reshape(-1, self.width)
        x = self._normalize("norm", x)
        for n in range(self.layers):
            q, k, v = (self._heads(self._multiply(f"{n}.{name}", x), texts) for name in ("query", "key", "value"))
            share = q @ np.ascontiguousarray(k.swapaxes(2, 3)) * np.float32((self.width / self.heads) ** -0.5) + unseen
            share -= share.max(-1, keepdims=True)
            np.exp(share, out=share)
            share /= share.sum(-1, keepdims=True)
            seen = np.ascontiguousarray((share @ v).swapaxes(1, 2)).reshape(-1, self.width)
            x = self._normalize(f"{n}.norm1", x + self._multiply(f"{n}.join", seen))
            x = self._normalize(f"{n}.norm2", x + self._multiply(f"{n}.narrow", _gelu(self._multiply(f"{n}.widen", x))))
        x = x.reshape(texts, length, -1) * used[..., None]
        x = self._multiply("last", x.sum(1, dtype=np.float32) / used.sum(1, keepdims=True, dtype=np.float32))
        return x / np.linalg.norm(x, axis=1, keepdims=True)

    def _multiply(self, name: str, x: np.ndarray) -> np.ndarray:
        # Two flat tables. Numpy is many times slower with stacks of them.
        return x @ self._w[f"{name}.weight"].T + self._w[f"{name}.bias"]

    def _heads(self, x: np.ndarray, texts: int) -> np.ndarray:
        parts = x.reshape(texts, -1, self.heads, self.width // self.heads)
        return np.ascontiguousarray(parts.swapaxes(1, 2))

    def _normalize(self, name: str, x: np.ndarray) -> np.ndarray:
        x = x - x.mean(-1, keepdims=True)
        x /= np.sqrt((x * x).mean(-1, keepdims=True) + 1e-12)
        return x * self._w[f"{name}.weight"] + self._w[f"{name}.bias"]


def _gelu(x: np.ndarray) -> np.ndarray:
    out = np.take(GELU, ((x + 8) * STEPS + 0.5).astype(np.int32), mode="clip")
    out += np.maximum(x - 8, 0)
    return out


def _unpack(tensor: dict, raw: bytes, group: int) -> np.ndarray:
    """Weights as 32-bit numbers again. In the file they are whole numbers with scales."""
    shape, bits = tensor["shape"], tensor["bits"]
    size = math.prod(shape)
    if bits == 32:
        return np.frombuffer(raw, np.float32, size, tensor["at"]).reshape(shape)
    run = group if bits == 4 else shape[1]
    scales = np.frombuffer(raw, np.float32, size // run, tensor["at"])
    start = tensor["at"] + scales.nbytes
    if bits == 8:
        whole = np.frombuffer(raw, np.int8, size, start)
    else:
        pairs = np.frombuffer(raw, np.int8, size // 2, start)
        whole = np.stack([(pairs << 4).astype(np.int8) >> 4, pairs >> 4], axis=1)
    return (whole.reshape(-1, run) * scales[:, None]).reshape(shape)


class Memory:
    """The vectors of texts, as bytes. Each text goes through the model once. The result stays
    in the crawl store, so after the first build only new and changed skills take time."""

    def __init__(self, store: Store, encoder: Encoder, progress=None):
        self._store, self._encoder, self._progress = store, encoder, progress
        self._known = store.vectors()
        self._used: set[bytes] = set()

    def questions(self, texts: list[str]) -> np.ndarray:
        """For what people say. The model expects certain words before a question."""
        return self.skills([self._encoder.before_question + text for text in texts])

    def skills(self, texts: list[str], chunk: int = 512) -> np.ndarray:
        keys = [hashlib.sha1(f"{self._encoder.id}\n{text}".encode()).digest() for text in texts]
        self._used.update(keys)
        new = {key: text for key, text in zip(keys, texts) if key not in self._known}
        order = sorted(new, key=lambda key: len(new[key]))
        for start in range(0, len(order), chunk):
            part = order[start : start + chunk]
            rows = to_bytes(self._encoder.encode([new[key] for key in part]))
            fresh = {key: row.tobytes() for key, row in zip(part, rows)}
            self._store.put_vectors(fresh.items())
            self._known |= fresh
            if self._progress:
                self._progress("Working out what each skill is for", start + len(part), len(order))
        return np.frombuffer(b"".join(self._known[key] for key in keys), np.int8).reshape(len(keys), -1)

    def forget_unused(self) -> None:
        self._store.keep_vectors(self._used)


def to_bytes(vectors: np.ndarray) -> np.ndarray:
    return np.clip(np.rint(vectors / STEP), -127, 127).astype(np.int8)


def from_bytes(rows: np.ndarray) -> np.ndarray:
    return rows.astype(np.float32) * np.float32(STEP)


def scaled(likeness: np.ndarray) -> np.ndarray:
    """From 0 to about 1. The model gives texts that share nothing a likeness of about 0.2, and
    hardly any pair more than 0.7. Same as in site/js/search.js."""
    return np.maximum(0, (likeness - 0.2) / 0.5)
