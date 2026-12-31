// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { firstGiven, settable } from "../../model/automations.js";
import { operandsOf } from "../../model/formula.js";
import { numberOf, numberText } from "../../model/numbers.js";
import { kindOf, typeOf } from "../../model/types.js";
import { formulaInput } from "./formula.js";

const YES_NO = [
  { value: "true", title: "Có" },
  { value: "false", title: "Không" },
];
const NOW = { date: ["today", "Hôm nay"], datetime: ["now", "Lúc chạy"], person: ["me", "Người đang thao tác"] };
const NO_FIXED = new Set(["reference", "multi_choice"]);

function sourceOf(given) {
  if (given.formula !== undefined) {
    return "formula";
  }
  if (given.copy !== undefined) {
    return "copy";
  }
  return given.row ? "row" : given.clear ? "clear" : "value";
}

// Danh sách trường nhận giá trị khi đổi trường hoặc thêm dòng
export function givenRows({ id, editor, entity, target, values, rowless, put, problem, refresh }) {
  if (!target) {
    return null;
  }
  const fields = settable(target);
  const operands = rowless ? [] : operandsOf(editor.manifest, entity);
  const free = fields.filter((field) => !values.some((given) => given.field === field.name));

  function valueInput(given, field, place) {
    const box = id("gia-tri", place);
    const type = typeOf(field);
    const set = (value) => put((step) => (step.values[place] = { field: field.name, value }), `gia-tri-${place}`);
    const common = { "aria-label": `Giá trị của ${field.title}` };
    if (type === "choice") {
      return selectInput(box, given.value, field.choices.map((choice) => ({ value: choice.value, title: choice.title })), set, common);
    }
    if (type === "boolean") {
      return selectInput(box, String(given.value), YES_NO, (value) => set(value === "true"), common);
    }
    if (type === "person") {
      return h("span", { class: "muted given-text" }, NOW.person[1]);
    }
    if (type === "integer" || type === "number") {
      return textInput(box, numberText(given.value), (typed) => set(numberOf(typed)), { ...common, inputmode: "decimal", onblur: refresh });
    }
    if (type in NOW) {
      return h("span", { class: "muted given-text" }, NOW[type][1]);
    }
    if (type === "time") {
      return h("input", { ...common, id: box, type: "time", class: "input", value: given.value, onchange: (event) => set(event.target.value) });
    }
    return textInput(box, given.value, set, { ...common, onblur: refresh });
  }

  function row(given, place) {
    const field = fields.find((item) => item.name === given.field);
    if (!field) {
      return h("li", { class: "given", "data-key": id("dat", place) }, h("span", { class: "field-problem" }, "Trường này không còn nữa."), drop(place));
    }
    const source = sourceOf(given);
    const alike = operands.filter((item) => kindOf(item.entity, item.field, editor.kinds) === kindOf(target, field, editor.kinds) && item.field.entity === field.entity && Boolean(item.field.many) === Boolean(field.many));
    const sources = [
      ...(NO_FIXED.has(typeOf(field)) ? [] : [{ value: "value", title: "Giá trị cố định" }]),
      ...(alike.length > 0 ? [{ value: "copy", title: "Lấy từ trường" }] : []),
      ...(field.entity === entity.name && !rowless ? [{ value: "row", title: "Chính dòng này" }] : []),
      ...(rowless || NO_FIXED.has(typeOf(field)) || ["person", "choice"].includes(typeOf(field)) ? [] : [{ value: "formula", title: "Công thức" }]),
      ...(field.required ? [] : [{ value: "clear", title: "Để trống" }]),
    ];
    const turn = (to) =>
      put((step) => {
        const fresh = { value: firstGiven(editor.manifest, entity, field), copy: { copy: alike[0]?.name }, row: { row: true }, clear: { clear: true }, formula: { formula: "" } }[to];
        step.values[place] = { field: field.name, ...(to === "value" && fresh.value === undefined ? { value: "me" } : fresh) };
      });
    const wrong = problem(place);
    return h(
      "li",
      { class: "given", "data-key": id("dat", place) },
      selectInput(id("truong", place), field.name, [field, ...free].map((item) => ({ value: item.name, title: item.title })), (name) => put((step) => (step.values[place] = { field: name, ...firstGiven(editor.manifest, entity, fields.find((item) => item.name === name)) })), { "aria-label": "Trường" }),
      selectInput(id("nguon", place), source, sources, turn, { "aria-label": `Nguồn giá trị của ${field.title}` }),
      source === "value" ? valueInput(given, field, place) : null,
      source === "copy" ? selectInput(id("lay", place), given.copy, alike.map((item) => ({ value: item.name, title: item.title })), (name) => put((step) => (step.values[place] = { field: field.name, copy: name })), { "aria-label": "Lấy từ trường" }) : null,
      ["row", "clear", "formula"].includes(source) ? h("span") : null,
      drop(place),
      source === "formula" ? formulaInput({ id: id("cong-thuc", place), field: { formula: given.formula }, operands, kinds: editor.kinds, kind: null, problem: wrong, put: (text) => put((step) => (step.values[place] = { field: field.name, formula: text }), `cong-thuc-${place}`), refresh }) : null,
      wrong && source !== "formula" ? h("p", { class: "field-problem" }, wrong) : null,
    );
  }

  const drop = (place) => h("button", { type: "button", class: "icon-button small", "aria-label": "Bỏ trường này", onclick: () => put((step) => step.values.splice(place, 1)) }, icon("close"));
  const add = () => put((step) => step.values.push({ field: free[0].name, ...firstGiven(editor.manifest, entity, free[0]) }));
  return h(
    "div",
    { class: "field field-wide", "data-key": id("dat") },
    h("span", { class: "field-label" }, "Giá trị các trường"),
    h("ol", { class: "givens" }, values.map(row)),
    values.length === 0 ? h("p", { class: "field-hint" }, "Chưa đặt giá trị cho trường nào.") : null,
    problem() && !values.some((_, place) => problem(place)) ? h("p", { class: "field-problem" }, problem()) : null,
    button("Thêm trường", add, { kind: "secondary", symbol: "plus", disabled: free.length === 0 }),
  );
}
