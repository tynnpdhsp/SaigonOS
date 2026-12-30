// SPDX-License-Identifier: Apache-2.0
import { fromLocal, toLocal } from "../../../shared/js/utils/format.js";
import { plain } from "../../../shared/js/utils/names.js";
import { dayIn, momentIn, timeIn } from "./days.js";
import { formatProblem, tooManyDecimals } from "./errors.js";
import { FORMATS } from "./formats.js";
import { alias, isComputed, kindOf, nameOf } from "./model.js";
import { decimalsOf, numberIn } from "./numbers.js";
import { valueText } from "./values.js";

const NO_ACCESS = "Không có quyền xem";
const TYPED = new Set(["number", "date", "datetime", "time"]);
const YES = new Set(["co", "x", "true", "1", "dung", "yes", "v"]);
const NO = new Set(["khong", "false", "0", "sai", "no"]);
const NOT_IMPORTED = new Set(["file"]);
const ISO_DAY = /^\d{4}-\d{2}-\d{2}/;
const ISO_MOMENT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;
const MAKER = [
  { title: "Người tạo", kind: "text", width: 24, read: (row) => row.owner_name },
  { title: "Lúc tạo", kind: "datetime", width: 18, read: (row) => toLocal(row.created_at) },
];
const WIDTHS = { number: 16, date: 14, datetime: 18, time: 10, boolean: 12 };

class WrongCell extends Error {}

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
      const found = row[alias(field)];
      return found ? model.entity(field.entity).nameOf(found) : NO_ACCESS;
    }
    case "person":
      return row[nameOf(field)] ?? null;
    case "file":
      return value.map((file) => file.name).join("; ");
    default:
      return valueText(field, value);
  }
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

export function sheetColumns(model, entity) {
  const own = entity.fields.map((field) => ({
    title: field.unit ? `${field.title} (${field.unit})` : field.title,
    kind: field.plain ? "plain" : TYPED.has(kindOf(field)) ? kindOf(field) : "text",
    width: WIDTHS[kindOf(field)] ?? (field.type === "long_text" ? 48 : 28),
    read: cellOf(model, field),
  }));
  return [...own, ...MAKER];
}

export const importable = (entity) => entity.fields.filter((field) => !isComputed(field) && !NOT_IMPORTED.has(field.type) && entity.edits(field));

function numberFrom(field, cell) {
  const number = typeof cell === "number" ? cell : numberIn(String(cell));
  if (number === null) {
    throw new WrongCell("không phải là số");
  }
  if (field.type === "integer" && !Number.isSafeInteger(number)) {
    throw new WrongCell("không phải là số nguyên");
  }
  if (field.decimals !== undefined && decimalsOf(number) > field.decimals) {
    throw new WrongCell(tooManyDecimals(field.decimals).replace(/\.$/, "").toLowerCase());
  }
  if (number < (field.min ?? -Infinity) || number > (field.max ?? Infinity)) {
    throw new WrongCell("nằm ngoài khoảng cho phép");
  }
  return number;
}

function momentFrom(field, cell) {
  const text = String(cell).trim();
  const day = ISO_DAY.test(text) ? text.slice(0, 10) : dayIn(text.split(/\s/)[0]);
  if (field.type === "time") {
    return (timeIn(text) ?? timeIn(text.slice(0, 5))) || fail("không phải là giờ, ví dụ 08:30");
  }
  if (!day) {
    fail("không phải là ngày, ví dụ 31/12/2026");
  }
  if (field.type === "date") {
    return day;
  }
  return fromLocal(ISO_MOMENT.test(text) ? text : (momentIn(text) ?? `${day}T00:00`));
}

function fail(reason) {
  throw new WrongCell(reason);
}

function choiceFrom(field, text) {
  const wanted = plain(text).trim();
  return field.choices.find((choice) => plain(choice.title) === wanted || choice.value === text)?.value ?? fail(`không có trong các lựa chọn: ${field.choices.map((choice) => choice.title).join(", ")}`);
}

function truthFrom(cell) {
  const text = plain(String(cell)).trim();
  return YES.has(text) || (NO.has(text) ? false : fail("phải là Có hoặc Không"));
}

function textFrom(field, cell) {
  const text = String(cell).trim();
  if (text.length > field.max_length) {
    fail(`dài quá ${field.max_length} ký tự`);
  }
  if (field.format && !FORMATS[field.format].test(text)) {
    fail(formatProblem(field.format).replace(/^Hãy nhập /, "phải là ").replace(/\.$/, ""));
  }
  return field.type === "text" ? text.replace(/\s*\n\s*/g, " ") : text;
}

function linkFrom(known, cell, what) {
  const found = known?.get(plain(String(cell)).trim()) ?? [];
  if (found.length === 1) {
    return found[0];
  }
  return fail(found.length === 0 ? `không tìm thấy ${what} này` : `có ${found.length} ${what} cùng tên này`);
}

export function valueFrom(field, cell, known) {
  switch (field.type) {
    case "integer":
    case "number":
      return numberFrom(field, cell);
    case "boolean":
      return typeof cell === "boolean" ? cell : truthFrom(cell);
    case "date":
    case "datetime":
    case "time":
      return momentFrom(field, cell);
    case "choice":
      return choiceFrom(field, String(cell).trim());
    case "multi_choice":
      return [...new Set(String(cell).split(/[,;\n]/).map((text) => text.trim()).filter(Boolean).map((text) => choiceFrom(field, text)))];
    case "reference":
      return linkFrom(known, cell, "dữ liệu");
    case "person":
      return linkFrom(known, cell, "người");
    default:
      return textFrom(field, cell);
  }
}

export function rowFrom(columns, cells) {
  const values = {};
  const problems = [];
  for (const { field, at, known, fallback } of columns) {
    const cell = at === null ? null : (cells[at] ?? null);
    try {
      values[field.name] = cell === null || cell === "" ? fallback : valueFrom(field, cell, known);
      if (values[field.name] === null && field.required && field.show_when.length === 0) {
        problems.push(`${field.title}: chưa có giá trị`);
      }
    } catch (error) {
      if (!(error instanceof WrongCell)) {
        throw error;
      }
      values[field.name] = null;
      problems.push(`${field.title}: "${cell}" ${error.message}`);
    }
  }
  return { values, problems };
}

export function matched(fields, titles) {
  const wanted = titles.map((title) => plain(String(title ?? "")).replace(/\s*\([^)]*\)\s*$/, "").trim());
  return fields.map((field) => {
    const at = wanted.findIndex((title) => title !== "" && (title === plain(field.title).replace(/\s*\([^)]*\)\s*$/, "").trim() || title === field.name.replaceAll("_", " ") || title === field.name));
    return at < 0 ? null : at;
  });
}
