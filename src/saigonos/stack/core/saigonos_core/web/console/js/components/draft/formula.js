// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { bracketed, FUNCTIONS, shownFormula, storedFormula } from "../../model/formula.js";
import { KIND_TITLES, kindOf } from "../../model/types.js";

const LIMIT = "1000";
let typing = null;

export function formulaInput({ id, field, operands, kinds, kind, problem, put, refresh }) {
  const text = typing?.id === id ? typing.text : shownFormula(field.formula, operands);

  function type(event) {
    typing = { id, text: event.target.value };
    put(storedFormula(typing.text, operands));
  }

  function leave() {
    if (typing?.id === id) {
      const stored = storedFormula(bracketed(typing.text, operands), operands);
      typing = null;
      put(stored);
    }
    refresh();
  }

  function insert(piece, back = 0) {
    const area = document.getElementById(id);
    area.focus();
    area.setRangeText(piece, area.selectionStart, area.selectionEnd, "end");
    area.setSelectionRange(area.selectionEnd - back, area.selectionEnd - back);
    area.dispatchEvent(new Event("input"));
  }

  const chip = (label, about, onclick) => h("button", { type: "button", class: "chip", title: about, onmousedown: (event) => event.preventDefault(), onclick }, label);
  const usable = operands.filter((item) => !["link", "links", "list", "file"].includes(kindOf(item.entity, item.field, kinds)));
  const wrong = problem && document.activeElement?.id !== id ? problem : null;
  return h(
    "div",
    { class: "field field-wide", "data-key": `field-${id}` },
    h("label", { for: id, class: "field-label" }, "Công thức", h("span", { class: "needed", "aria-hidden": "true" }, " *")),
    h("textarea", { id, class: "input formula", rows: "2", maxlength: LIMIT, spellcheck: "false", placeholder: "Ví dụ: [Số lượng] * [Đơn giá]", oninput: type, onblur: leave }, text),
    wrong ? h("p", { class: "field-problem", role: "alert" }, wrong) : h("p", { class: "field-hint" }, kind ? `Kết quả là ${KIND_TITLES[kind]}.` : "Bấm tên trường hoặc tên hàm bên dưới để chèn vào công thức."),
    h("div", { class: "chips" }, usable.map((item) => chip(item.title, `Chèn trường ${item.title}`, () => insert(`[${item.title}]`)))),
    h("div", { class: "chips" }, FUNCTIONS.map(({ name, about }) => chip(name, about, () => insert(`${name}()`, 1)))),
  );
}
