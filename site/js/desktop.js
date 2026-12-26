// Extra controls that only the Windows app has: renewing the catalog.

import { day, full, h } from "./dom.js";

const RESULT = { renewed: "The catalog is up to date now.", current: "You already have the newest catalog." };

export function start() {
  document.documentElement.classList.add("app");
  const button = document.getElementById("catalog-menu");
  const line = h("p", { role: "status" });
  const bar = h("progress", { max: 1, "aria-label": "Progress" });
  const about = h("p", {});
  const update = h("button", { type: "button", class: "button", onclick: () => begin("update") }, "Get the newest catalog");
  const scan = h("button", { type: "button", class: "button quiet", onclick: () => begin("scan") }, "Scan GitHub from this computer");
  const box = h("dialog", { class: "panel", "aria-label": "Update catalog" },
    h("h2", {}, "Update catalog"), about, update,
    h("p", {}, "Or run the scraper yourself. It needs the GitHub command line tool, signed in. The first scan takes two hours or more and about 4 GB of disk space. You can close the app and continue later."),
    scan, line, bar, h("form", { method: "dialog" }, h("button", { class: "button quiet" }, "Close")));
  document.body.append(box);
  button.hidden = false;
  button.onclick = () => {
    show();
    box.showModal();
  };

  let timer;
  let watched = false;
  async function begin(job) {
    watched = true;
    await window.pywebview.api[job]();
    show();
  }

  async function show() {
    clearTimeout(timer);
    const now = await window.pywebview.api.status();
    about.textContent = `Your catalog is from ${day(now.built)} and lists ${full(now.listed)} skills.`;
    update.disabled = scan.disabled = Boolean(now.job);
    bar.hidden = !now.job;
    if (now.total > 1) bar.value = now.done / now.total;
    else bar.removeAttribute("value");
    line.textContent = now.job ? `${now.line}${now.total > 1 ? `, ${Math.floor((100 * now.done) / now.total)}%` : ""}` : now.error ?? "";
    if (now.job) timer = setTimeout(show, 500);
    else if (watched && now.finished) {
      watched = false;
      line.textContent = RESULT[now.finished];
      if (now.finished === "renewed") line.append(" ", h("button", { type: "button", class: "button small", onclick: () => location.reload() }, "Show it"));
    }
  }
}
