// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { fromLocal, toLocal } from "../../../shared/js/utils/format.js";
import { localIn, localText } from "../utils/days.js";
import { numberIn, numberText } from "../utils/numbers.js";
import { picker } from "./picker.js";

const NEEDED = "Hãy nhập giá trị.";
const NOT_CHOSEN = "Hãy chọn một giá trị.";
const DAY_SHAPE = ["ngày/tháng/năm", "Hãy nhập ngày theo dạng 31/12/2026."];
const MOMENT_SHAPE = ["ngày/tháng/năm giờ:phút", "Hãy nhập theo dạng 31/12/2026 08:30."];

class InvalidValue extends Error {}

function rangeOf({ min = null, max = null }) {
  if (min === null) {
    return `Giá trị lớn nhất là ${numberText(max)}.`;
  }
  return max === null
    ? `Giá trị nhỏ nhất là ${numberText(min)}.`
    : `Giá trị phải từ ${numberText(min)} đến ${numberText(max)}.`;
}

function textBox(field, id, value) {
  const common = { id, class: "input", spellcheck: "false", maxlength: String(field.max_length) };
  const input =
    field.type === "long_text"
      ? h("textarea", { ...common, rows: "5" }, value ?? "")
      : h("input", { ...common, type: "text", autocomplete: "off", value });
  return { input, read: () => input.value.trim() || null };
}

function numberBox(field, id, value) {
  const whole = field.type === "integer";
  const input = h("input", {
    id,
    class: "input",
    type: "text",
    inputmode: whole ? "numeric" : "decimal",
    autocomplete: "off",
    value: value === null ? null : numberText(value),
    onblur: () => {
      const typed = numberIn(input.value);
      input.value = typed === null ? input.value : numberText(typed);
    },
  });
  function read() {
    if (input.value.trim() === "") {
      return null;
    }
    const number = numberIn(input.value);
    if (number === null || (whole && !Number.isSafeInteger(number))) {
      throw new InvalidValue(whole ? "Hãy nhập một số nguyên." : "Hãy nhập một số.");
    }
    if (number < (field.min ?? -Infinity) || number > (field.max ?? Infinity)) {
      throw new InvalidValue(rangeOf(field));
    }
    return number;
  }
  return { input, read };
}

function dayBox(field, id, value) {
  const timed = field.type === "datetime";
  const [shape, wrong] = timed ? MOMENT_SHAPE : DAY_SHAPE;
  const start = value && localText(timed ? toLocal(value) : value);
  const input = h("input", { id, class: "input", type: "text", inputmode: "numeric", autocomplete: "off", placeholder: shape, value: start });
  const native = h("input", {
    type: timed ? "datetime-local" : "date",
    tabindex: "-1",
    "aria-hidden": "true",
    onchange: () => {
      input.value = native.value ? localText(native.value) : "";
    },
  });
  const opener = h("button", { type: "button", class: "day-opener", "aria-label": "Chọn trong lịch", onclick: open }, icon("calendar"));

  function open() {
    native.value = localIn(input.value, timed) ?? "";
    native.showPicker();
  }

  function read() {
    if (input.value.trim() === "") {
      return null;
    }
    const found = localIn(input.value, timed);
    if (!found) {
      throw new InvalidValue(wrong);
    }
    return timed ? fromLocal(found) : found;
  }
  return { input, node: h("div", { class: "day" }, input, native, opener), read };
}

function choiceBox(field, id, value) {
  const choices = field.type === "boolean" ? [{ value: "true", title: "Có" }, { value: "false", title: "Không" }] : field.choices;
  const current = value === null ? "" : String(value);
  const blank = field.required && current ? [] : [h("option", { value: "", selected: !current }, "Chưa chọn")];
  const input = h(
    "select",
    { id, class: "input" },
    blank,
    choices.map((choice) => h("option", { value: choice.value, selected: choice.value === current }, choice.title)),
  );
  function read() {
    if (input.value === "") {
      return null;
    }
    return field.type === "boolean" ? input.value === "true" : input.value;
  }
  return { input, read };
}

function boxOf(model, field, id, value, linked) {
  switch (field.type) {
    case "integer":
    case "number":
      return numberBox(field, id, value);
    case "date":
    case "datetime":
      return dayBox(field, id, value);
    case "boolean":
    case "choice":
      return choiceBox(field, id, value);
    case "reference":
      return picker(model.entity(field.entity), id, linked);
    default:
      return textBox(field, id, value);
  }
}

export function control(model, field, value, linked) {
  const id = `o-${field.name}`;
  const box = boxOf(model, field, id, value, linked);
  const chosen = ["boolean", "choice", "reference"].includes(field.type);
  const hint = field.hint ? h("p", { id: `${id}-hint`, class: "field-hint" }, field.hint) : null;
  const problem = h("p", { id: `${id}-problem`, class: "field-problem", role: "alert", hidden: true });
  box.input.setAttribute("aria-describedby", hint ? `${id}-hint ${id}-problem` : `${id}-problem`);
  if (field.required) {
    box.input.setAttribute("aria-required", "true");
  }

  function fail(text) {
    problem.textContent = text;
    problem.hidden = !text;
    box.input.toggleAttribute("aria-invalid", Boolean(text));
  }

  function read() {
    fail("");
    try {
      const found = box.read();
      if (found === null && field.required) {
        throw new InvalidValue(chosen ? NOT_CHOSEN : NEEDED);
      }
      return { ok: true, value: found };
    } catch (error) {
      if (!(error instanceof InvalidValue)) {
        throw error;
      }
      fail(error.message);
      return { ok: false };
    }
  }

  const mark = field.required ? h("span", { class: "needed", "aria-hidden": "true" }, " *") : null;
  const node = h(
    "div",
    { class: field.type === "long_text" ? "field field-wide" : "field", oninput: () => fail(""), onchange: () => fail("") },
    h("label", { for: id, class: "field-label" }, field.title, mark),
    box.node ?? box.input,
    hint,
    problem,
  );
  return { field, node, read, fail, focus: () => box.input.focus() };
}
