// SPDX-License-Identifier: Apache-2.0
import { ask } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { labeled, selectInput } from "../../../shared/js/components/labeled.js";
import { fromLocal } from "../../../shared/js/utils/format.js";
import { colleagues, people } from "../services/rows.js";
import { choicesOf } from "../utils/groups.js";
import { dayAt, dayNumber } from "../utils/moments.js";
import { PERIODS } from "../utils/periods.js";
import { control } from "./fields.js";
import { picker, rowsOf } from "./picker.js";

const FIELD = "loc-truong";
const WAY = "loc-cach";
const CHOOSE = "Hãy chọn hoặc nhập giá trị để lọc.";
const FILLED = [
  { value: "set", title: "Có giá trị" },
  { value: "null", title: "Để trống" },
];
const WAYS = {
  choice: [{ value: "in", title: "Là một trong" }],
  date: [{ value: "during", title: "Trong khoảng có sẵn" }, { value: "between", title: "Từ ngày tới ngày" }],
  number: [{ value: "between", title: "Từ số tới số" }],
  person: [{ value: "me", title: "Là tôi" }, { value: "eq", title: "Là người" }],
  link: [{ value: "eq", title: "Là" }],
};

function groupOf(entity, field) {
  const kind = entity.kindAt(field.name);
  if (choicesOf(field)) {
    return "choice";
  }
  return { date: "date", datetime: "date", number: "number", person: "person", people: "person", link: "link", links: "link" }[kind] ?? "text";
}

export const limitable = (entity) => [
  ...(entity.flow ? [entity.flow.field] : []),
  ...entity.fields,
  ...["owner", "owner_unit", "created_at", "updated_at", ...(entity.flow ? ["due_at"] : [])].map((name) => entity.shown(name)),
];

function ticks(field) {
  const boxes = choicesOf(field).map((choice) => h("input", { type: "checkbox", value: String(choice.value) }));
  const node = h("div", { class: "choices", role: "group", "aria-label": field.title }, choicesOf(field).map((choice, index) => h("label", { class: "choice" }, boxes[index], h("span", {}, choice.title))));
  return { node, read: () => boxes.filter((box) => box.checked).map((box) => box.value) };
}

function between(entity, field) {
  const day = groupOf(entity, field) === "date";
  const plain = { name: field.name, type: day ? "date" : "number", title: "", show_when: [] };
  const [first, last] = ["Từ", "Đến"].map((title, index) => control(entity, { ...plain, title }, null, { prefix: `loc-${index}` }));
  const moment = entity.kindAt(field.name) === "datetime";
  function read() {
    const [from, to] = [first.read(), last.read()];
    if (!from.ok || !to.ok) {
      return null;
    }
    const start = from.value === null ? [] : [[field.name, "gte", moment ? fromLocal(`${from.value}T00:00`) : from.value]];
    const end = to.value === null ? [] : [moment ? [field.name, "lt", fromLocal(`${dayAt(dayNumber(to.value) + 1)}T00:00`)] : [field.name, "lte", to.value]];
    return [...start, ...end];
  }
  return { node: h("div", { class: "fields" }, first.node, last.node), read };
}

function someone(entity, field) {
  const find = field.name === "owner" ? (typed, signal) => colleagues(typed, signal) : (typed, signal) => people(entity, field, typed, signal);
  return picker({ open: true, find, titleOf: (person) => person.full_name, noteOf: (person) => person.unit, nameOf: (person) => person.full_name }, "loc-nguoi", null);
}

function valueFor(entity, field, way) {
  if (way === "in") {
    const box = ticks(field);
    return { node: box.node, read: () => (box.read().length > 0 ? [[field.name, box.read().length > 1 ? "in" : "eq", box.read().length > 1 ? box.read() : box.read()[0]]] : []) };
  }
  if (way === "during") {
    const input = selectInput("loc-ky", "this_month", PERIODS, () => {});
    return { node: labeled("loc-ky", "Khoảng", input, { wide: true }), read: () => [[field.name, "during", input.value]] };
  }
  if (way === "between") {
    return between(entity, field);
  }
  if (way === "eq") {
    const target = field.entity && entity.model.entity(field.entity);
    const box = target ? picker(rowsOf(target, target.naming), "loc-dong", null) : someone(entity, field);
    return { node: labeled(target ? "loc-dong" : "loc-nguoi", target ? target.title : "Người", box.node, { wide: true }), read: () => (box.read() === null ? [] : [[field.name, "eq", box.read()]]) };
  }
  return { node: null, read: () => [[field.name, way === "me" ? "eq" : way, way === "me" ? "me" : null]] };
}

export async function limitDialog(entity) {
  const fields = limitable(entity);
  let field = fields[0];
  let value = null;
  const area = h("div", { class: "limit-value" });

  function choose(way) {
    value = valueFor(entity, field, way);
    area.replaceChildren(...[value.node].filter(Boolean));
  }

  const wayBox = h("div", { class: "field" });
  function drawWays() {
    const ways = [...(WAYS[groupOf(entity, field)] ?? []), ...FILLED];
    wayBox.replaceChildren(h("label", { for: WAY, class: "field-label" }, "Cách lọc"), selectInput(WAY, ways[0].value, ways, choose));
    choose(ways[0].value);
  }

  const picked = selectInput(FIELD, field.name, fields.map(({ name, title }) => ({ value: name, title })), (name) => {
    field = fields.find((item) => item.name === name);
    drawWays();
  });
  drawWays();
  const found = await ask({
    title: "Thêm bộ lọc",
    body: [h("div", { class: "fields" }, labeled(FIELD, "Trường", picked), wayBox), area],
    action: "Lọc",
    async work(done) {
      const limits = value.read();
      if (!limits) {
        return "";
      }
      if (limits.length === 0) {
        return CHOOSE;
      }
      done(limits);
      return null;
    },
  });
  return found?.value ?? [];
}
