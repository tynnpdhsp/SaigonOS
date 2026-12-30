// SPDX-License-Identifier: Apache-2.0
import { h } from "./dom.js";

export function labeled(id, title, control, { hint = null, problem = null, needed = false, wide = false } = {}) {
  const typing = document.activeElement?.id === id;
  return h(
    "div",
    { class: wide ? "field field-wide" : "field", "data-key": `field-${id}` },
    h("label", { for: id, class: "field-label" }, title, needed ? h("span", { class: "needed", "aria-hidden": "true" }, " *") : null),
    control,
    hint ? h("p", { class: "field-hint" }, hint) : null,
    problem && !typing ? h("p", { class: "field-problem", role: "alert" }, problem) : null,
  );
}

export function textInput(id, value, oninput, props = {}) {
  return h("input", { id, type: "text", class: "input", autocomplete: "off", spellcheck: "false", value: value ?? "", oninput: (event) => oninput(event.target.value), ...props });
}

export function selectInput(id, value, items, onchange, props = {}) {
  return h(
    "select",
    { id, class: "input", onchange: (event) => onchange(event.target.value), ...props },
    items.map((item) => h("option", { value: item.value, selected: item.value === (value ?? "") }, item.title)),
  );
}

export function tick(id, title, checked, onchange, hint = null) {
  return h(
    "label",
    { class: "choice", "data-key": id },
    h("input", { id, type: "checkbox", checked, onchange: (event) => onchange(event.target.checked) }),
    h("span", {}, h("span", { class: "choice-name" }, title), hint ? h("span", { class: "choice-text" }, hint) : null),
  );
}
