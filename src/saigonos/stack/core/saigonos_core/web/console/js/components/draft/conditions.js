// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { kindOf } from "../../model/types.js";
import { numberOf, numberText } from "../../model/numbers.js";

const MOST = 10;
const ORDERED = [
  ["=", "bằng"],
  ["!=", "khác"],
  ["<", "nhỏ hơn"],
  ["<=", "nhỏ hơn hoặc bằng"],
  [">", "lớn hơn"],
  [">=", "lớn hơn hoặc bằng"],
];
const IN_TIME = [
  ["=", "đúng"],
  ["!=", "khác"],
  ["<", "trước"],
  ["<=", "không sau"],
  [">", "sau"],
  [">=", "không trước"],
];
const EITHER = [
  ["=", "là"],
  ["!=", "không là"],
];
const SAME_PERSON = [
  ["=", "là"],
  ["!=", "không là"],
];
const WORDS = {
  number: ORDERED,
  date: IN_TIME,
  datetime: IN_TIME,
  time: IN_TIME,
  text: EITHER,
  boolean: [["=", "là"]],
  list: [
    ["=", "có chọn"],
    ["!=", "không chọn"],
  ],
  person: SAME_PERSON,
  link: [],
  file: [],
};
const ALWAYS = [
  ["filled", "có giá trị"],
  ["empty", "để trống"],
];
const NOW = { date: ["today", "hôm nay"], datetime: ["now", "lúc này"], person: ["me", "người đang nhập"] };
const YES_NO = [
  { value: "true", title: "Có" },
  { value: "false", title: "Không" },
];
const NATIVE = { date: "date", datetime: "datetime-local", time: "time" };
const PICK = { value: "", title: "Chọn trường" };

const items = (pairs) => pairs.map(([value, title]) => ({ value, title }));

function firstValue(kind, field) {
  if (field.choices) {
    return field.choices[0]?.value;
  }
  return { boolean: true, person: "me" }[kind];
}

export function conditionList({ id, conditions, operands, kinds, change, problemOf, refresh, more = "Thêm điều kiện", moving = true }) {
  const kindFor = (name) => {
    const found = operands.find((item) => item.name === name);
    return found ? kindOf(found.entity, found.field, kinds) : null;
  };

  function choose(condition, name) {
    const found = operands.find((item) => item.name === name);
    const kind = kindFor(name);
    const [op] = (WORDS[kind] ?? [])[0] ?? ALWAYS[0];
    const value = found && op === "=" ? firstValue(kind, found.field) : undefined;
    return { field: name, op, ...(value === undefined ? {} : { value }) };
  }

  function valueInput(box, condition, kind, field, set) {
    const { value } = condition;
    const common = { "aria-label": "Giá trị so sánh" };
    if (field.choices) {
      return selectInput(box, value, field.choices.map((choice) => ({ value: choice.value, title: choice.title })), set, common);
    }
    if (kind === "boolean") {
      return selectInput(box, String(value), YES_NO, (chosen) => set(chosen === "true"), common);
    }
    if (NATIVE[kind]) {
      const shown = kind === "datetime" ? value?.slice(0, 16) : value;
      const keep = (typed) => set(typed && kind === "datetime" ? `${typed}:00+07:00` : typed);
      return h("input", { ...common, id: box, type: NATIVE[kind], class: "input", value: shown ?? "", onchange: (event) => keep(event.target.value) });
    }
    if (kind === "number") {
      return textInput(box, numberText(value), (typed) => set(numberOf(typed)), { ...common, inputmode: "decimal", placeholder: "Giá trị", onblur: refresh });
    }
    return textInput(box, value, set, { ...common, placeholder: "Giá trị", onblur: refresh });
  }

  function sideOf(condition, kind, place) {
    const box = `${id}-${place}`;
    const like = operands.filter((item) => item.name !== condition.field && kindFor(item.name) === kind && !item.field.choices);
    const now = moving || condition.value === NOW[kind]?.[0] ? NOW[kind] : null;
    const sides = [...(kind === "person" ? [] : [["value", "giá trị"]]), ...(now ? [now] : []), ...(like.length > 0 && WORDS[kind] !== EITHER && kind !== "boolean" ? [["other", "trường khác"]] : [])];
    const side = condition.other !== undefined ? "other" : now && condition.value === now[0] ? now[0] : "value";
    const set = (key, value) =>
      change((list) => {
        const { field, op } = list[place];
        list[place] = { field, op, ...(value === undefined || value === "" ? {} : { [key]: value }) };
      }, `${box}-${key}`);
    const turn = (to) => set(to === "other" ? "other" : "value", to === "other" ? like[0].name : to === "value" ? undefined : to);
    if (sides.length === 0) {
      return null;
    }
    const { field } = operands.find((item) => item.name === condition.field);
    return [
      sides.length > 1 || kind === "person" ? selectInput(`${box}-ve`, side, items(sides), turn, { "aria-label": "So sánh với" }) : null,
      side === "value" && kind !== "person" ? valueInput(`${box}-gia-tri`, condition, kind, field, (value) => set("value", value)) : null,
      side === "other" ? selectInput(`${box}-truong-khac`, condition.other, like.map((item) => ({ value: item.name, title: item.title })), (name) => set("other", name), { "aria-label": "Trường khác" }) : null,
    ];
  }

  function row(condition, place) {
    const box = `${id}-${place}`;
    const kind = kindFor(condition.field);
    const words = [...(WORDS[kind] ?? []), ...ALWAYS];
    const op = condition.op ?? "=";
    const wrong = problemOf(place);
    const known = kind !== null;
    return h(
      "li",
      { class: "condition", "data-key": box },
      h(
        "div",
        { class: "condition-parts" },
        selectInput(`${box}-truong`, known ? condition.field : "", [...(known ? [] : [PICK]), ...operands.map((item) => ({ value: item.name, title: item.title }))], (name) => change((list) => (list[place] = choose(list[place], name))), { "aria-label": "Trường cần xét" }),
        known
          ? selectInput(`${box}-phep`, op, items(words), (next) =>
              change((list) => {
                const { field, ...rest } = list[place];
                list[place] = ALWAYS.some(([name]) => name === next) ? { field, op: next } : { value: firstValue(kind, operands.find((item) => item.name === field).field), ...rest, field, op: next };
              }), { "aria-label": "Phép so sánh" })
          : null,
        known && op !== "filled" && op !== "empty" ? sideOf(condition, kind, place) : null,
      ),
      h("button", { type: "button", class: "icon-button small", "aria-label": `Bỏ điều kiện ${place + 1}`, onclick: () => change((list) => list.splice(place, 1)) }, icon("close")),
      wrong ? h("p", { class: "field-problem" }, wrong) : null,
    );
  }

  return h(
    "div",
    { class: "conditions", "data-key": id },
    conditions.length > 0 ? h("ol", {}, conditions.map(row)) : null,
    button(more, () => change((list) => list.push({ field: "", op: "filled" })), { kind: "secondary", symbol: "plus", disabled: conditions.length >= MOST || operands.length === 0 }),
  );
}
