// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { link } from "../../../shared/js/components/link.js";
import { table } from "../../../shared/js/components/table.js";
import { isNumeric, shown } from "../utils/values.js";

const COLUMNS = 6;

export function columnsOf(entity, without = null) {
  const main = entity.field(entity.label);
  const others = entity.fields.filter((field) => field !== main && field.type !== "long_text" && field.name !== without);
  return [main, ...others].slice(0, main ? COLUMNS : COLUMNS + 1);
}

export function rowTable({ model, entity, rows, columns, headers, empty, go }) {
  function cellOf(field, row, first) {
    const content = first ? link(entity.path(row.id), entity.nameOf(row)) : shown(model, field, row);
    return h("td", { class: first ? "cell-main" : isNumeric(field) ? "nowrap number" : field.unique ? "nowrap" : null }, content);
  }

  function open(event, row) {
    if (!event.target.closest("a, button") && !String(getSelection())) {
      go(entity.path(row.id));
    }
  }

  const lines = rows.map((row) =>
    h(
      "tr",
      { class: "row-link", onclick: (event) => open(event, row) },
      columns.map((field, index) => cellOf(field, row, index === 0)),
    ),
  );
  return table(headers ?? columns.map((field) => [field?.title ?? entity.title]), lines, empty);
}
