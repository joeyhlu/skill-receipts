// Runs the search and the conversation away from the page, so typing never stutters.

import { get, getEncoder, receipt, unpack } from "./catalog.js";
import { Chat } from "./chat.js";
import { Finder } from "./search.js";

const known = (async () => {
  const [raw, situations] = await Promise.all([get("catalog.json"), get("situations.json")]);
  return new Finder(unpack(raw), situations, raw.names);
})();

let wordsOnly = false;

const ready = (async () => {
  const understanding = Promise.all([
    getEncoder((share) => wordsOnly || self.postMessage({ loaded: share })), get("vectors.bin", "arrayBuffer"), get("phrases.bin", "arrayBuffer"),
  ]);
  understanding.catch(() => {}); // Handled below, once the catalog is there.
  const finder = await known;
  try {
    const [encoder, vectors, phrases] = await understanding;
    finder.attach(encoder, new Int8Array(vectors), new Int8Array(phrases));
  } catch {
    wordsOnly = true; // Without the language model it can still match words.
    self.postMessage({ wordsOnly });
  }
  return { finder, chat: new Chat(finder, (skill) => receipt(skill.id)) };
})();

const calls = {
  async say(text, options) {
    const { chat } = await ready;
    return options ? chat.search(text, options) : chat.reply(text);
  },
  async find(text) {
    const { finder } = await ready;
    const { rows, request } = finder.search(text, { limit: 400 });
    return { ids: rows.map((row) => row.id), text: request.changed ? request.text : null };
  },
};

self.onmessage = async ({ data: { ticket, call, args } }) => {
  try {
    self.postMessage({ ticket, result: await calls[call](...args) });
  } catch (error) {
    self.postMessage({ ticket, error: String(error?.message ?? error) });
  }
};
