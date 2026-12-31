// SPDX-License-Identifier: Apache-2.0
import { toLocal } from "../../../shared/js/utils/format.js";
import { alias, isComputed, kindOf, nameOf } from "./model.js";
import { valueText } from "./values.js";

const NO_ACCESS = "Không có quyền xem";
const TYPED = new Set(["number", "date", "datetime", "time"]);
const NOT_IMPORTED = new Set(["file"]);
const MAKER = [
  { title: "Người tạo", kind: "text", width: 24, read: (row) => row.owner_name },
  { title: "Lúc tạo", kind: "datetime", width: 18, read: (row) => toLocal(row.created_at) },
];
const WIDTHS = { number: 16, date: 14, datetime: 18, time: 10, boolean: 12 };

const titlesOf = (field, values) => field.choices.filter((choice) => values.includes(choice.value)).map((choice) => choice.title).join(", ");

export function cellText(model, field, row) {
  const value = row[field.name] ?? null;
  if (value === null) {
    return null;
  }
  switch (field.type) {
    case "choice":
      return titlesOf(field, [value]);
    case "multi_choice":
      return titlesOf(field, value);
    case "reference": {
      const found = [row[alias(field)] ?? []].flat();
      return found.length > 0 ? found.map((item) => model.entity(field.entity).nameOf(item)).join(", ") : NO_ACCESS;
    }
    case "person":
      return row[nameOf(field)] ?? null;
    case "file":
      return value.map((file) => file.name).join("; ");
    default:
      return valueText(field, value);
  }
}

// Tên của dòng trên một màn hình, lấy từ trường mà màn hình chọn
export function titleOn(model, entity, screen, row) {
  return (screen.label && cellText(model, entity.shown(screen.label), row)) ?? entity.nameOf(row);
}

function cellOf(model, field) {
  const kind = kindOf(field);
  if (!TYPED.has(kind)) {
    return (row) => cellText(model, field, row);
  }
  return (row) => {
    const value = row[field.name] ?? null;
    return value === null || kind === "number" || kind === "date" ? value : kind === "datetime" ? toLocal(value) : value.slice(0, 5);
  };
}

export const columnOf = (model, field, title = field.title) => ({
  title: field.unit ? `${title} (${field.unit})` : title,
  kind: field.plain ? "plain" : TYPED.has(kindOf(field)) ? kindOf(field) : "text",
  width: WIDTHS[kindOf(field)] ?? (field.type === "long_text" ? 48 : 28),
  read: cellOf(model, field),
});

export function sheetColumns(model, entity) {
  return [...[entity.flow?.field, ...entity.fields].filter(Boolean).map((field) => columnOf(model, field)), ...MAKER];
}

export const importable = (entity) => entity.fields.filter((field) => !isComputed(field) && !NOT_IMPORTED.has(field.type) && entity.edits(field));
