// A small language model that turns text into a vector, run right here on the page.
//
// The model is MongoDB's mdbr-leaf-ir (Apache-2.0): a transformer of six layers. The
// scraper runs the same weights over every skill (src/skill_receipts/embed.py), so a
// question and the skills that answer it end up near each other. tests/vectors.json
// holds both programs to the same output.

const WORD = /[a-z0-9]+|[^\sa-z0-9]/gu;

// GELU, looked up instead of computed. Above 8 it is the number itself, below -8 it is 0.
const STEPS = 512;
const GELU = Float32Array.from({ length: 16 * STEPS + 1 }, (_, n) => {
  const x = n / STEPS - 8;
  return (x * (1 + erf(x / Math.SQRT2))) / 2;
});

function erf(x) {
  // Abramowitz and Stegun, 7.1.26. The error stays under 0.0000002.
  const t = 1 / (1 + 0.3275911 * Math.abs(x));
  const tail = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))));
  return Math.sign(x) * (1 - tail * Math.exp(-x * x));
}

export class Encoder {
  /** @param {object} about model.json  @param {ArrayBuffer} weights weights.bin */
  constructor(about, weights) {
    this.about = about;
    this.dims = about.dims;
    this.ids = new Map(about.pieces.map((piece, n) => [piece, n]));
    this.w = Object.fromEntries(Object.entries(about.tensors).filter(([, t]) => t.bits > 4).map(([name, t]) => [name, unpack(t, weights)]));
    // The table of words stays packed: it is the largest, and a question needs few of its rows.
    const { at, shape } = about.tensors.words;
    const size = shape[0] * shape[1];
    this.wordScales = new Float32Array(weights, at, size / about.group);
    this.wordPairs = new Int8Array(weights, at + this.wordScales.byteLength, size / 2);
  }

  /** Is this a whole word the model knows? Doubles as an English dictionary. */
  knows(word) {
    return this.ids.has(word);
  }

  /** Numbers of the word pieces of a text, between a start and an end mark. */
  pieces(text) {
    const clean = text.toLowerCase().normalize("NFD").replace(/\p{Mn}/gu, "");
    const ids = (clean.match(WORD) ?? []).flatMap((word) => this.#split(word));
    return [this.ids.get("[CLS]"), ...ids.slice(0, this.about.positions - 2), this.ids.get("[SEP]")];
  }

  // Repeatedly take the longest piece in the vocabulary.
  #split(word) {
    const out = [];
    for (let start = 0; start < word.length; ) {
      let end = word.length;
      let id;
      while (end > start && (id = this.ids.get((start ? "##" : "") + word.slice(start, end))) === undefined) end--;
      if (end === start) return [this.ids.get("[UNK]")];
      out.push(id);
      start = end;
    }
    return out;
  }

  /** Adds the numbers of one word piece, two of which share a byte. */
  #addWord(id, x, to) {
    const { width, group } = this.about;
    for (let d = 0; d < width; d += 2) {
      const from = id * width + d;
      const pair = this.wordPairs[from / 2];
      const scale = this.wordScales[Math.floor(from / group)];
      x[to + d] += ((pair << 28) >> 28) * scale;
      x[to + d + 1] += (pair >> 4) * scale;
    }
  }

  /** The unit vector of a question. Skills were encoded without the words put in front here. */
  question(text) {
    return this.encode(this.about.query + text);
  }

  encode(text) {
    const { w } = this;
    const { width, heads, layers } = this.about;
    const ids = this.pieces(text);
    const count = ids.length;
    let x = w.positions.slice(0, count * width);
    ids.forEach((id, n) => this.#addWord(id, x, n * width));
    normalize(x, w["norm.weight"], w["norm.bias"]);
    for (let n = 0; n < layers; n++) {
      const step = (name, input) => multiply(input, w[`${n}.${name}.weight`], w[`${n}.${name}.bias`]);
      const seen = attend(step("query", x), step("key", x), step("value", x), count, heads);
      x = normalize(add(step("join", seen), x), w[`${n}.norm1.weight`], w[`${n}.norm1.bias`]);
      x = normalize(add(step("narrow", gelu(step("widen", x))), x), w[`${n}.norm2.weight`], w[`${n}.norm2.bias`]);
    }
    const mean = new Float32Array(width);
    for (let at = 0; at < x.length; at++) mean[at % width] += x[at] / count;
    const out = multiply(mean, w["last.weight"], w["last.bias"]);
    const length = Math.hypot(...out);
    return out.map((v) => v / length);
  }
}

/** Weights as 32-bit numbers. Most are bytes in the file, with a scale for every row. */
function unpack({ at, shape, bits }, buffer) {
  const [rows, width = 1] = shape;
  if (bits === 32) return new Float32Array(buffer, at, rows * width);
  const scales = new Float32Array(buffer, at, rows);
  const whole = new Int8Array(buffer, at + scales.byteLength, rows * width);
  const out = new Float32Array(rows * width);
  for (let n = 0; n < out.length; n++) out[n] = whole[n] * scales[Math.floor(n / width)];
  return out;
}

/**
 * Every row of `x` times the weights, plus the bias. Nearly all the time goes into this.
 * Taking two rows, two outputs and two inputs at once made it the fastest of the ways tried.
 */
function multiply(x, weights, bias) {
  const outs = bias.length;
  const ins = weights.length / outs;
  const rows = x.length / ins;
  const out = new Float32Array(rows * outs);
  for (let j = 0; j < outs; j += 2) {
    const a = j * ins;
    const b = a + ins;
    for (let r = 0; r < rows; r += 2) {
      // With an odd number of rows, the last one is its own neighbour.
      const next = r + 1 < rows ? 1 : 0;
      const p = r * ins;
      const q = p + next * ins;
      let pa = bias[j];
      let pb = bias[j + 1];
      let qa = pa;
      let qb = pb;
      for (let k = 0; k < ins; k += 2) {
        const p0 = x[p + k];
        const p1 = x[p + k + 1];
        const q0 = x[q + k];
        const q1 = x[q + k + 1];
        const a0 = weights[a + k];
        const a1 = weights[a + k + 1];
        const b0 = weights[b + k];
        const b1 = weights[b + k + 1];
        pa += p0 * a0 + p1 * a1;
        pb += p0 * b0 + p1 * b1;
        qa += q0 * a0 + q1 * a1;
        qb += q0 * b0 + q1 * b1;
      }
      const to = r * outs + j;
      out[to] = pa;
      out[to + 1] = pb;
      out[to + next * outs] = qa;
      out[to + next * outs + 1] = qb;
    }
  }
  return out;
}

/** Lets every word piece gather from the others, weighted by how much each matters to it. */
function attend(q, k, v, count, heads) {
  const width = q.length / count;
  const size = width / heads;
  const out = new Float32Array(q.length);
  const share = new Float32Array(count);
  for (let h = 0; h < width; h += size) {
    for (let i = 0; i < count; i++) {
      let top = -Infinity;
      for (let j = 0; j < count; j++) {
        let sum = 0;
        for (let d = h; d < h + size; d++) sum += q[i * width + d] * k[j * width + d];
        share[j] = sum / Math.sqrt(size);
        if (share[j] > top) top = share[j];
      }
      let all = 0;
      for (let j = 0; j < count; j++) all += share[j] = Math.exp(share[j] - top);
      for (let j = 0; j < count; j++) {
        const part = share[j] / all;
        for (let d = h; d < h + size; d++) out[i * width + d] += part * v[j * width + d];
      }
    }
  }
  return out;
}

function gelu(x) {
  for (let n = 0; n < x.length; n++) {
    const v = x[n];
    x[n] = v >= 8 ? v : v <= -8 ? 0 : GELU[((v + 8) * STEPS + 0.5) | 0];
  }
  return x;
}

function add(x, y) {
  for (let n = 0; n < x.length; n++) x[n] += y[n];
  return x;
}

/** Layer normalization, in place. */
function normalize(x, gain, bias) {
  const width = gain.length;
  for (let at = 0; at < x.length; at += width) {
    let mean = 0;
    for (let d = 0; d < width; d++) mean += x[at + d];
    mean /= width;
    let spread = 0;
    for (let d = 0; d < width; d++) spread += (x[at + d] - mean) ** 2;
    const scale = 1 / Math.sqrt(spread / width + 1e-12);
    for (let d = 0; d < width; d++) x[at + d] = (x[at + d] - mean) * scale * gain[d] + bias[d];
  }
  return x;
}

export function dot(a, b) {
  let sum = 0;
  for (let d = 0; d < a.length; d++) sum += a[d] * b[d];
  return sum;
}
