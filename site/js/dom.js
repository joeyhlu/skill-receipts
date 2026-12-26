// Small helpers for building the page. Text from the catalog is always set as text, never
// as HTML: it was written by strangers.

export function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "style") for (const [name, v] of Object.entries(value)) el.style.setProperty(name, v);
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...kids.flat(3).filter((kid) => kid !== undefined && kid !== null && kid !== false));
  return el;
}

const SVG = "http://www.w3.org/2000/svg";

export function svg(tag, props = {}, ...kids) {
  const el = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(props)) el.setAttribute(key, value);
  el.append(...kids);
  return el;
}

const ICONS = {
  check: "M4.500 12.500 10 18 19.500 7",
  copy: "M9 9h10v11H9zM15 9V4H5v11h4",
  out: "M9 5H5v14h14v-4M13 5h6v6M19 5l-9 9",
  back: "M14 6l-6 6 6 6",
};

export function icon(name) {
  return svg("svg", { viewBox: "0 0 24 24", class: "icon", "aria-hidden": "true" }, svg("path", { d: ICONS[name] }));
}

export function short(number) {
  if (number < 1000) return String(number);
  if (number < 1e6) return `${number < 9950 ? (number / 1000).toFixed(1).replace(/\.0$/, "") : Math.round(number / 1000)}K`;
  return `${(number / 1e6).toFixed(1).replace(/\.0$/, "")}M`;
}

export const full = (number) => number.toLocaleString("en-US");

export function plural(count, one, many = `${one}s`) {
  return `${full(count)} ${count === 1 ? one : many}`;
}

export function day(iso) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString("en-US", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

/** A button that copies text and says so. */
export function copyButton(text, label = "Copy") {
  const said = h("span", {}, label);
  const button = h("button", { type: "button", class: "button quiet small", onclick: copy }, icon("copy"), said);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const box = h("textarea", { class: "offscreen", readonly: true });
      box.value = text;
      document.body.append(box);
      box.select();
      document.execCommand("copy");
      box.remove();
    }
    said.textContent = "Copied";
    setTimeout(() => (said.textContent = label), 1600);
  }
  return button;
}
