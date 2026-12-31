// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { dayIn, dayText, localText, momentIn, timeIn } from "../../../shared/js/utils/days.js";
import { fromLocal, toLocal } from "../../../shared/js/utils/format.js";
import { formatProblem, FORMATS, tooManyDecimals } from "../../../shared/js/utils/formats.js";
import { decimalsOf, measured, numberIn, numberText } from "../../../shared/js/utils/numbers.js";
import { shown, valueText } from "../utils/values.js";
import { fileBox } from "./files.js";
import { manyPicker, peopleOf, picker, rowsOf } from "./picker.js";

const NEEDED = "Hãy nhập giá trị.";
const NOT_CHOSEN = "Hãy chọn một giá trị.";
const LATER = "Tính khi lưu";
const SENDING = "File đang tải lên. Hãy đợi ít giây rồi lưu lại.";
const YES_NO = [{ value: "true", title: "Có" }, { value: "false", title: "Không" }];
const MODES = { email: "email", phone: "tel", url: "url" };
const MOMENTS = {
  date: { native: "date", shape: "ngày/tháng/năm", wrong: "Hãy nhập ngày theo dạng 31/12/2026.", read: dayIn, show: dayText, start: (value) => value },
  datetime: {
    native: "datetime-local",
    shape: "ngày/tháng/năm giờ:phút",
    wrong: "Hãy nhập theo dạng 31/12/2026 08:30.",
    read: momentIn,
    show: localText,
    start: toLocal,
    keep: fromLocal,
  },
  time: { native: "time", shape: "giờ:phút", wrong: "Hãy nhập giờ theo dạng 08:30.", read: timeIn, show: (value) => value, start: (value) => value.slice(0, 5) },
};
const CHOSEN = new Set(["boolean", "choice", "multi_choice", "reference", "person"]);

class InvalidValue extends Error {}

function rangeOf({ min = null, max = null, unit }) {
  if (min === null) {
    return `Giá trị lớn nhất là ${measured(max, unit)}.`;
  }
  return max === null ? `Giá trị nhỏ nhất là ${measured(min, unit)}.` : `Giá trị phải từ ${numberText(min)} đến ${measured(max, unit)}.`;
}

function textBox(field, id, value) {
  const common = { id, class: "input", spellcheck: "false", maxlength: String(field.max_length) };
  const input =
    field.type === "long_text"
      ? h("textarea", { ...common, rows: "5" }, value ?? "")
      : h("input", { ...common, type: "text", inputmode: MODES[field.format], autocomplete: "off", value });
  function read() {
    const typed = input.value.trim();
    if (typed && field.format && !FORMATS[field.format].test(typed)) {
      throw new InvalidValue(formatProblem(field.format));
    }
    return typed || null;
  }
  return { input, read };
}

function numberBox(field, id, value) {
  const whole = field.type === "integer";
  const input = h("input", {
    id,
    class: "input",
    type: "text",
    inputmode: whole ? "numeric" : "decimal",
    autocomplete: "off",
    value: value === null ? null : numberText(value, field.plain),
    onblur: () => {
      const typed = numberIn(input.value);
      input.value = typed === null ? input.value : numberText(typed, field.plain);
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
    if (field.decimals !== undefined && decimalsOf(number) > field.decimals) {
      throw new InvalidValue(tooManyDecimals(field.decimals));
    }
    if (number < (field.min ?? -Infinity) || number > (field.max ?? Infinity)) {
      throw new InvalidValue(rangeOf(field));
    }
    return number;
  }
  return field.unit ? { input, read, node: h("div", { class: "measured" }, input, h("span", { class: "unit" }, field.unit)) } : { input, read };
}

function momentBox(field, id, value) {
  const { native: kind, shape, wrong, read: parse, show, start, keep = (found) => found } = MOMENTS[field.type];
  const input = h("input", { id, class: "input", type: "text", inputmode: "numeric", autocomplete: "off", placeholder: shape, value: value && show(start(value)) });
  const native = h("input", {
    type: kind,
    tabindex: "-1",
    "aria-hidden": "true",
    onchange: () => {
      input.value = native.value ? show(native.value) : "";
      input.dispatchEvent(new Event("change", { bubbles: true }));
    },
  });
  const opener = h("button", { type: "button", class: "day-opener", "aria-label": kind === "time" ? "Chọn giờ" : "Chọn trong lịch", onclick: open }, icon(kind === "time" ? "clock" : "calendar"));

  function open() {
    native.value = parse(input.value.trim()) ?? "";
    native.showPicker();
  }

  function read() {
    if (input.value.trim() === "") {
      return null;
    }
    const found = parse(input.value.trim());
    if (!found) {
      throw new InvalidValue(wrong);
    }
    return keep(found);
  }
  return { input, node: h("div", { class: "day" }, input, native, opener), read };
}

function choiceBox(field, id, value) {
  const choices = field.type === "boolean" ? YES_NO : field.choices;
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

function choicesBox(field, id, value) {
  const boxes = field.choices.map((choice, index) =>
    h("input", { type: "checkbox", id: index === 0 ? id : null, value: choice.value, checked: value?.includes(choice.value) ?? false }),
  );
  const node = h(
    "div",
    { class: "choices", role: "group", "aria-label": field.title },
    field.choices.map((choice, index) => h("label", { class: "choice" }, boxes[index], h("span", {}, choice.title))),
  );
  function read() {
    const found = boxes.filter((box) => box.checked).map((box) => box.value);
    return found.length > 0 ? found : null;
  }
  return { input: boxes[0], node, read };
}

function attached(field, id, value) {
  const box = fileBox(field, id, value);
  function read() {
    if (box.busy()) {
      throw new InvalidValue(SENDING);
    }
    return box.read();
  }
  return { ...box, read };
}

function boxOf(entity, field, id, value, linked) {
  switch (field.type) {
    case "integer":
    case "number":
      return numberBox(field, id, value);
    case "date":
    case "datetime":
    case "time":
      return momentBox(field, id, value);
    case "boolean":
    case "choice":
      return choiceBox(field, id, value);
    case "multi_choice":
      return choicesBox(field, id, value);
    case "reference":
      return (field.many ? manyPicker : picker)(rowsOf(entity.model.entity(field.entity), entity.columnsFor(field)), id, linked);
    case "person":
      return (field.many ? manyPicker : picker)(peopleOf(entity, field), id, linked);
    case "file":
      return attached(field, id, value);
    default:
      return textBox(field, id, value);
  }
}

const placeOf = (field) => (field.wide || field.type === "long_text" ? "field field-wide" : "field");

export function control(entity, field, value, { linked = null, prefix = "o", note = null } = {}) {
  const id = `${prefix}-${field.name}`;
  const box = boxOf(entity, field, id, value, linked);
  const told = [field.hint, note].filter(Boolean).join(" ");
  const hint = told ? h("p", { id: `${id}-hint`, class: "field-hint" }, told) : null;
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

  function peek() {
    try {
      return box.read();
    } catch (error) {
      if (error instanceof InvalidValue) {
        return null;
      }
      throw error;
    }
  }

  function read() {
    fail("");
    if (node.hidden) {
      return { ok: true, value: null };
    }
    try {
      const found = box.read();
      if (found === null && field.required) {
        throw new InvalidValue(field.type === "file" ? "Hãy chọn file." : CHOSEN.has(field.type) ? NOT_CHOSEN : NEEDED);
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
    { class: placeOf(field), oninput: () => fail(""), onchange: () => fail("") },
    h("label", { for: id, class: "field-label" }, field.title, mark),
    box.node ?? box.input,
    hint,
    problem,
  );
  return { field, node, read, peek, fail, linked: box.linked ?? (() => null), focus: () => box.input.focus() };
}

export function fixed(entity, field, row) {
  return h(
    "div",
    { class: placeOf(field) },
    h("span", { class: "field-label" }, field.title),
    h("div", { class: "result" }, shown(entity.model, field, row, true) ?? h("span", { class: "muted" }, "Chưa có")),
  );
}

export const unseen = (field) => h("div", { class: placeOf(field) }, h("span", { class: "field-label" }, field.title), h("div", { class: "result" }, h("span", { class: "muted" }, "Không được xem")));

export function result(field, prefix = "o") {
  const id = `${prefix}-${field.name}`;
  const output = h("output", { id, class: "result" });
  const node = h(
    "div",
    { class: placeOf(field) },
    h("label", { for: id, class: "field-label" }, field.title),
    output,
    field.hint ? h("p", { class: "field-hint" }, field.hint) : null,
  );
  function show(value) {
    const blank = value === null ? "" : LATER;
    output.textContent = value === null || value === undefined ? blank : valueText(field, value);
    output.classList.toggle("muted", value === undefined);
  }
  return { field, node, show };
}
