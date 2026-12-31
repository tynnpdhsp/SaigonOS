// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { panel } from "../../../shared/js/components/panel.js";
import { inner } from "../../../shared/js/utils/names.js";
import { isComputed, kindOf } from "../utils/model.js";
import { rowForm } from "./rowform.js";

const WORDY = new Set(["text", "link", "list"]);
const EDGE = 96;

const wordy = (field) => WORDY.has(kindOf(field));

function fitting(box, fields) {
  const least = fields.reduce((sum, field) => sum + (wordy(field) ? 220 : 136), EDGE);
  box.style.setProperty("--columns", [...fields.map((field) => (wordy(field) ? "minmax(0, 2fr)" : "minmax(0, 1fr)")), "32px"].join(" "));
  new ResizeObserver(([{ contentRect }]) => box.classList.toggle("wide", contentRect.width >= least)).observe(box);
}

export function linesForm({ blank: part }, rows, totals, changed) {
  const name = inner(part.title);
  const fields = part.fields.filter((field) => (field.type !== "code" || rows.length > 0) && (rows.length > 0 || isComputed(field) || part.edits(field)));
  const list = h("ol", { class: "line-list" });
  const empty = h("p", { class: "empty" }, `Chưa có ${name} nào.`);
  let forms = [];
  let made = 0;

  function add(row = null) {
    made += 1;
    const form = rowForm(part, { row, prefix: `o-${part.name}-${made}` });
    const item = h(
      "li",
      { class: "line" },
      fields.map((field) => form.nodeOf(field)),
      h("button", { type: "button", class: "icon-button small line-remove", "aria-label": `Bỏ ${name} này`, onclick: () => remove(form, item) }, icon("close")),
    );
    forms.push(form);
    list.append(item);
    return form;
  }

  function remove(form, item) {
    forms = forms.filter((other) => other !== form);
    item.remove();
    changed();
  }

  rows.forEach((row) => add(row));
  const head = h("div", { class: "line-head", "aria-hidden": "true" }, fields.map((field) => h("span", { title: field.hint }, field.title, field.required ? h("span", { class: "needed" }, " *") : null)));
  const box = h("div", { class: "lines" }, head, list, empty);
  fitting(box, fields);
  const more = button(
    `Thêm ${name}`,
    () => {
      const form = add();
      changed();
      form.controlOf(fields.find((field) => form.controlOf(field)))?.focus();
    },
    { kind: "secondary", symbol: "plus" },
  );
  const node = panel(
    part.title,
    [
      box,
      h("div", { class: "line-end" }, more, h("div", { class: "line-totals" }, totals)),
    ],
    { flush: true },
  );

  return {
    part,
    node,
    add,
    refresh() {
      empty.hidden = forms.length > 0;
      head.hidden = forms.length === 0;
      return forms.map((form) => form.refresh());
    },
    read() {
      const kept = forms.filter((form) => !form.untouched());
      const found = kept.map((form) => [form, form.read()]);
      return {
        wrong: found.map(([, { wrong }]) => wrong).find(Boolean) ?? null,
        values: found.map(([form, { values }]) => (form.id === null ? values : { id: form.id, ...values })),
      };
    },
  };
}
