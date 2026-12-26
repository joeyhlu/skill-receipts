// Loads the data files and turns their compact rows into skill objects.

import { Encoder } from "./embed.js";

export const TIERS = ["anthropic", "official", "maker", "screened", "community"];

export function unpack(raw) {
  const at = Object.fromEntries(raw.fields.map((name, n) => [name, n]));
  return raw.skills.map((row) => {
    const [repo, stars, pushed, license, branch] = raw.repos[row[at.repo]];
    const slug = row[at.slug];
    return {
      id: `${repo}/${slug}`,
      slug,
      name: row[at.name] || slug,
      repo,
      stars,
      pushed,
      license,
      branch,
      publisher: raw.publishers[row[at.publisher]],
      tier: TIERS[row[at.tier]],
      topics: [row[at.topic], row[at.topic2]].filter(Boolean),
      grade: row[at.grade],
      without: row[at.without],
      with: row[at.with],
      cases: row[at.cases],
      installs: row[at.installs],
      prior: row[at.prior],
      about: row[at.about],
    };
  });
}

/** Fetches a data file. `how` is "json" or "arrayBuffer". */
export async function get(name, how = "json", folder = "data") {
  const answer = await fetch(new URL(`../${folder}/${name}`, import.meta.url));
  if (!answer.ok) throw new Error(`${name}: ${answer.status}`);
  return answer[how]();
}

/** The language model. `report` hears how much of it has arrived, from 0 to 1. */
export async function getEncoder(report) {
  const about = await get("model.json", "json", "model");
  const answer = await fetch(new URL("../model/weights.bin", import.meta.url));
  if (!answer.ok) throw new Error(`weights.bin: ${answer.status}`);
  const weights = new Uint8Array(about.size);
  let size = 0;
  for (const reader = answer.body.getReader(); ; ) {
    const { done, value } = await reader.read();
    if (done) break;
    weights.set(value, size);
    size += value.length;
    report(size / about.size);
  }
  if (size !== about.size) throw new Error("weights.bin is incomplete");
  return new Encoder(about, weights.buffer);
}

const shards = new Map();

/** The full record of one skill. Records are spread over 128 files. */
export async function receipt(id) {
  const n = crc32(id.toLowerCase()) % 128;
  if (!shards.has(n)) shards.set(n, get(`skills/${n}.json`));
  try {
    return (await shards.get(n))[id.toLowerCase()] ?? {};
  } catch (error) {
    shards.delete(n); // Let the next try fetch it again.
    throw error;
  }
}

let crcTable;

/** CRC-32, to find which file holds a skill's receipt. Same as zlib.crc32 in build.py. */
export function crc32(text) {
  crcTable ??= Uint32Array.from({ length: 256 }, (_, n) => {
    for (let bit = 0; bit < 8; bit++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
    return n;
  });
  let crc = ~0;
  for (const byte of new TextEncoder().encode(text)) crc = crcTable[(crc ^ byte) & 255] ^ (crc >>> 8);
  return ~crc >>> 0;
}
