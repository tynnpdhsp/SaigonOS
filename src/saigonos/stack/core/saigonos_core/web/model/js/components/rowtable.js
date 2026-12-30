// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { link } from "../../../shared/js/components/link.js";
import { table } from "../../../shared/js/components/table.js";
import { moment } from "../../../shared/js/utils/format.js";
import { paired } from "../../../shared/js/utils/names.js";
import { dueText, isLate } from "../utils/due.js";
import { WHOLE } from "../utils/model.js";
import { isNumeric, shown } from "../utils/values.js";

const COLUMNS = 6;
const SHORT = 24;
const DUE = "due_at";

export function columnsOf(entity, without = null) {
  const main = entity.whole ? undefined : entity.field(entity.label);
  const own = entity.flow ? [entity.flow.field] : [];
  const others = entity.fields.filter((field) => field !== main && field.type !== "long_text" && field.name !== without);
  return [main, ...own, ...others].slice(0, main ? COLUMNS : COLUMNS + 1);
}

// Cột của một màn hình: tên của dòng rồi tới các cột người dùng hoặc ứng dụng đã chọn
export function columnsIn(entity, names) {
  if (names.length === 0) {
    return columnsOf(entity);
  }
  const main = entity.field(entity.label);
  return [main, ...names.map((name) => entity.shown(name)).filter((field) => field && field !== main)];
}

export const styleOf = (field) => (isNumeric(field) ? "nowrap number" : field.unique || field.type === "code" ? "nowrap" : null);

function nameIn(entity, row) {
  return entity.whole ? entity.whole.nameOf(row[WHOLE] ?? { id: row.parent }) : entity.nameOf(row);
}

export const mainCell = (entity, row) => h("td", { class: "cell-main" }, link(entity.pathOf(row), paired(nameIn(entity, row))));

export function plainCell(model, field, row) {
  const due = field.name === DUE ? row[DUE] : null;
  if (due) {
    return h("td", { class: isLate(due) ? "nowrap late" : "nowrap" }, moment(due), h("div", { class: "cell-sub" }, dueText(due)));
  }
  const value = shown(model, field, row);
  if (typeof value !== "string") {
    return h("td", { class: styleOf(field) }, value);
  }
  const fits = value.length > SHORT ? null : value.includes(" ") ? "short" : "nowrap";
  return h("td", { class: styleOf(field) ?? fits }, paired(value));
}

export function opensRow(entity, row, go) {
  return (event) => {
    if (!event.target.closest("a, button, input, select, textarea, label") && !String(getSelection())) {
      go(entity.pathOf(row));
    }
  };
}

export function rowTable({ model, entity, rows, columns, empty, go }) {
  const lines = rows.map((row) => h("tr", { class: "row-link", onclick: opensRow(entity, row, go) }, columns.map((field, index) => (index === 0 ? mainCell(entity, row) : plainCell(model, field, row)))));
  return table(columns.map((field) => [field?.title ?? (entity.whole ?? entity).title]), lines, empty);
}

export function lineTable({ model, entity, rows, empty }) {
  const cells = rows.map((row) => h("tr", {}, entity.fields.map((field) => h("td", { class: styleOf(field) }, shown(model, field, row)))));
  return table(entity.fields.map((field) => [field.title]), cells, empty);
}
