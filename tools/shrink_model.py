"""Makes site/model/ from MongoDB's mdbr-leaf-ir (Apache-2.0). Needed once, and kept for the record.

    python tools/shrink_model.py

The original is 91 MB of 32-bit numbers. The site and the scraper read the same smaller copy:

* word vectors in 4 bits, with one scale for every 32 weights
* the other weights in 8 bits, with one scale for every row
* only the first 256 of 768 output numbers, which the model was trained to allow
* only the first 128 positions, and only word pieces written in ASCII

Its vectors keep a cosine of 0.998 with those of the original, and it picks the same skills
for all but one of 80 test requests.
"""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import urllib.request
from pathlib import Path

import numpy as np

SOURCE = "https://huggingface.co/MongoDB/mdbr-leaf-ir"
REVISION = "4262131b32c3182bd06e67e92ae69d7bd66e0c5c"
OUT = Path(__file__).parents[1] / "site" / "model"
DIMS, POSITIONS, GROUP = 256, 128, 32
QUERY = "Represent this sentence for searching relevant passages: "


def fetch(name: str, folder: Path) -> Path:
    target = folder / name.replace("/", "_")
    if not target.exists():
        print("fetching", name)
        urllib.request.urlretrieve(f"{SOURCE}/resolve/{REVISION}/{name}", target)
    return target


def read(path: Path) -> dict[str, np.ndarray]:
    """The tensors of a safetensors file."""
    raw = path.read_bytes()
    size = struct.unpack("<Q", raw[:8])[0]
    head = json.loads(raw[8 : 8 + size])
    head.pop("__metadata__", None)
    out = {}
    for name, about in head.items():
        start, end = about["data_offsets"]
        out[name] = np.frombuffer(raw[8 + size + start : 8 + size + end], np.float32).reshape(about["shape"])
    return out


def squeeze(weights: np.ndarray, bits: int) -> bytes:
    """Whole numbers and the scales that turn them back, whichever scale loses least."""
    top = 2 ** (bits - 1) - 1
    groups = weights.reshape(len(weights), -1, GROUP if bits == 4 else weights.shape[1])
    peak = np.abs(groups).max(-1, keepdims=True) + 1e-12
    scale, least = peak / top, np.full(peak.shape, np.inf)
    for share in np.linspace(0.6, 1, 17) if bits == 4 else (1.0,):
        tried = (peak * share / top).astype(np.float32)
        error = ((np.clip(np.rint(groups / tried), -top, top) * tried - groups) ** 2).sum(-1, keepdims=True)
        scale, least = np.where(error < least, tried, scale), np.minimum(error, least)
    scale = scale.astype(np.float32)
    whole = np.clip(np.rint(groups / scale), -top, top).astype(np.int8).reshape(-1)
    if bits == 4:
        whole = (whole[::2] & 15 | (whole[1::2] & 15) << 4).astype(np.uint8)
    return scale.tobytes() + whole.tobytes()


def main() -> None:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
    source = read(fetch("model.safetensors", folder))
    last = read(fetch("2_Dense/model.safetensors", folder))
    pieces = fetch("vocab.txt", folder).read_text(encoding="utf-8").split("\n")

    special = ["[PAD]", "[UNK]", "[CLS]", "[SEP]"]
    plain = [p for p in pieces if p and p.isascii() and not (p.startswith("[") and p.endswith("]") and len(p) > 2)]
    row = {piece: n for n, piece in enumerate(pieces)}
    kept = special + plain

    names = {"words": source["embeddings.word_embeddings.weight"][[row[piece] for piece in kept]]}
    # Every text is of the first kind, so that vector can be added to the positions for good.
    names["positions"] = (
        source["embeddings.position_embeddings.weight"][:POSITIONS] + source["embeddings.token_type_embeddings.weight"][0]
    )
    parts = {"embeddings.LayerNorm": "norm"}
    for n in range(6):
        old = f"encoder.layer.{n}"
        parts |= {
            f"{old}.attention.self.query": f"{n}.query",
            f"{old}.attention.self.key": f"{n}.key",
            f"{old}.attention.self.value": f"{n}.value",
            f"{old}.attention.output.dense": f"{n}.join",
            f"{old}.attention.output.LayerNorm": f"{n}.norm1",
            f"{old}.intermediate.dense": f"{n}.widen",
            f"{old}.output.dense": f"{n}.narrow",
            f"{old}.output.LayerNorm": f"{n}.norm2",
        }
    for old, new in parts.items():
        names[f"{new}.weight"], names[f"{new}.bias"] = source[f"{old}.weight"], source[f"{old}.bias"]
    names["last.weight"], names["last.bias"] = last["linear.weight"][:DIMS], last["linear.bias"][:DIMS]

    body = bytearray()
    layout = {}
    for name, weights in names.items():
        bits = 32 if weights.ndim == 1 else 4 if name == "words" else 8
        layout[name] = {"at": len(body), "shape": list(weights.shape), "bits": bits}
        body += weights.astype(np.float32).tobytes() if bits == 32 else squeeze(weights, bits)
        body += bytes(-len(body) % 4)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "weights.bin").write_bytes(body)
    about = {
        "id": "mdbr-leaf-ir-256-a", "source": SOURCE, "license": "Apache-2.0", "dims": DIMS, "width": 384, "heads": 12,
        "layers": 6, "positions": POSITIONS, "group": GROUP, "query": QUERY, "size": len(body), "tensors": layout,
        "pieces": kept,
    }  # fmt: skip
    (OUT / "model.json").write_text(json.dumps(about, separators=(",", ":")), encoding="utf-8")
    print(f"{len(body):,} bytes, {len(kept):,} word pieces")


if __name__ == "__main__":
    main()
