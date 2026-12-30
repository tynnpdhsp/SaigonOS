// SPDX-License-Identifier: Apache-2.0
import { h } from "./dom.js";

export function panel(title, body, { tools = null, flush = false } = {}) {
  return h(
    "section",
    { class: "panel" },
    h("div", { class: "panel-head" }, h("h2", {}, title), tools),
    h("div", { class: flush ? "panel-body flush" : "panel-body" }, body),
  );
}

export function facts(pairs) {
  return h(
    "dl",
    { class: "facts" },
    pairs.map(([name, value]) => h("div", {}, h("dt", {}, name), h("dd", {}, value))),
  );
}

export function list(items, none) {
  if (items.length < 2) {
    return items[0] ?? none;
  }
  return h("ul", { class: "plain" }, items.map((item) => h("li", {}, item)));
}

export function tile(label, value, note, warn = false) {
  return h(
    "div",
    { class: "tile" },
    h("span", { class: "tile-label" }, label),
    h("span", { class: "tile-value" }, value),
    h("span", { class: warn ? "tile-note warn" : "tile-note" }, note),
  );
}

export function tag(text, kind) {
  return h("span", { class: `tag tag-${kind}` }, text);
}
