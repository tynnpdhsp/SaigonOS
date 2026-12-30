// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { labeled } from "../../../../shared/js/components/labeled.js";
import { shownText, storedText } from "../../model/words.js";

const CHIPS = 24;
const typing = { id: null, text: "" };
const opened = new Set();

// Ô chữ chèn được giá trị của trường, viết bằng tên tiếng Việt trong ngoặc vuông
export function wordsInput({ id, title, text, operands, usable = operands, rows = 1, needed = false, problem = null, hint = null, most = 200, put, leave }) {
  const shown = typing.id === id ? typing.text : shownText(text, operands);
  const type = (event) => {
    Object.assign(typing, { id, text: event.target.value });
    put(storedText(typing.text, operands));
  };
  const insert = (name) => {
    const area = document.getElementById(id);
    area.focus();
    area.setRangeText(`[${name}]`, area.selectionStart, area.selectionEnd, "end");
    area.dispatchEvent(new Event("input"));
  };
  const common = {
    id,
    class: "input",
    spellcheck: "false",
    autocomplete: "off",
    maxlength: String(most),
    oninput: type,
    onblur: () => {
      typing.id = null;
      leave();
    },
  };
  const input = rows > 1 ? h("textarea", { ...common, rows: String(rows) }, shown) : h("input", { ...common, type: "text", value: shown });
  const chip = (operand) => h("button", { type: "button", class: "chip", onmousedown: (event) => event.preventDefault(), onclick: () => insert(operand.title) }, operand.title);
  const [first, extra] = [usable.filter((item) => !item.extra).slice(0, CHIPS), usable.filter((item) => item.extra).slice(0, CHIPS)];
  return [
    labeled(id, title, input, { wide: true, needed, problem, hint }),
    usable.length > 0
      ? h(
          "div",
          { class: "field field-wide words", "data-key": `${id}-chen` },
          h("details", { class: "insert", "data-key": `${id}-chen-truong`, open: opened.has(id), ontoggle: ({ target }) => (target.open ? opened.add(id) : opened.delete(id)) }, h("summary", {}, "Chèn giá trị của trường"), h("div", { class: "chips" }, first.map(chip)), extra.length > 0 ? h("div", { class: "chips" }, extra.map(chip)) : null),
        )
      : null,
  ];
}
