// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { link } from "../../../shared/js/components/link.js";
import { table } from "../../../shared/js/components/table.js";
import { WHOLE } from "../utils/model.js";
import { isNumeric, shown } from "../utils/values.js";

const COLUMNS = 6;

export function columnsOf(entity, without = null) {
  const main = entity.whole ? undefined : entity.field(entity.label);
  const own = entity.flow ? [entity.flow.field] : [];
  const others = entity.fields.filter((field) => field !== main && field.type !== "long_text" && field.name !== without);
  return [main, ...own, ...others].slice(0, main ? COLUMNS : COLUMNS + 1);
}

const styleOf = (field) => (isNumeric(field) ? "nowrap number" : field.unique || field.type === "code" ? "nowrap" : null);

function nameIn(entity, row) {
  return entity.whole ? entity.whole.nameOf(row[WHOLE] ?? { id: row.parent }) : entity.nameOf(row);
}

export function rowTable({ model, entity, rows, columns, headers, empty, go }) {
  function cellOf(field, row, first) {
    return first ? h("td", { class: "cell-main" }, link(entity.pathOf(row), nameIn(entity, row))) : h("td", { class: styleOf(field) }, shown(model, field, row));
  }

  function open(event, row) {
    if (!event.target.closest("a, button") && !String(getSelection())) {
      go(entity.pathOf(row));
    }
  }

  const lines = rows.map((row) =>
    h(
      "tr",
      { class: "row-link", onclick: (event) => open(event, row) },
      columns.map((field, index) => cellOf(field, row, index === 0)),
    ),
  );
  const named = columns.map((field) => [field?.title ?? (entity.whole ?? entity).title]);
  return table(headers ?? named, lines, empty);
}

export function lineTable({ model, entity, rows, empty }) {
  const cells = rows.map((row) => h("tr", {}, entity.fields.map((field) => h("td", { class: styleOf(field) }, shown(model, field, row)))));
  return table(entity.fields.map((field) => [field.title]), cells, empty);
}
