// SPDX-License-Identifier: Apache-2.0
import { BASE } from "../utils/site.js";
import { h, icon } from "./dom.js";

export function link(path, text, kind = "text-link") {
  return h("a", { href: `${BASE}${path}`, class: kind, "data-page": true }, text);
}

export function button(text, onclick, { kind = "primary", symbol = null, disabled = false } = {}) {
  const style = kind === "primary" ? "button" : `button button-${kind}`;
  return h("button", { type: "button", class: style, onclick, disabled }, symbol ? icon(symbol) : null, text);
}

export function outside(url, text, kind = "text-link") {
  return h("a", { href: url, class: kind, target: "_blank", rel: "noopener" }, text, icon("open"));
}
