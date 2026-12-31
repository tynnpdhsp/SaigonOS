// SPDX-License-Identifier: Apache-2.0
import { dayIn, localText, momentIn, timeIn } from "../utils/days.js";
import { fromLocal } from "../utils/format.js";
import { formatProblem, FORMATS, tooManyDecimals } from "../utils/formats.js";
import { plain } from "../utils/names.js";
import { decimalsOf, numberIn, numberText } from "../utils/numbers.js";

const YES = new Set(["co", "x", "true", "1", "dung", "yes", "v"]);
const NO = new Set(["khong", "false", "0", "sai", "no"]);
const ISO_DAY = /^\d{4}-\d{2}-\d{2}/;
const ISO_MOMENT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;

class WrongCell extends Error {}

export function cellShown(cell, plainNumber = false) {
  if (typeof cell === "number") {
    return numberText(cell, plainNumber);
  }
  if (typeof cell === "boolean") {
    return cell ? "Có" : "Không";
  }
  return ISO_DAY.test(cell ?? "") ? localText(cell) : (cell ?? "");
}

const exact = (text) => String(text ?? "").normalize("NFC").trim().toLowerCase();

export class Names {
  constructor() {
    this.ids = new Map();
  }

  add(name, id) {
    for (const key of new Set([`=${exact(name)}`, `~${plain(exact(name))}`])) {
      if (key.length > 1) {
        this.ids.set(key, new Set(this.ids.get(key)).add(id));
      }
    }
  }

  find(name) {
    return [...(this.ids.get(`=${exact(name)}`) ?? this.ids.get(`~${plain(exact(name))}`) ?? [])];
  }
}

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
  const same = (known) => field.choices.find(({ title }) => known(title) === known(text));
  return (same(exact) ?? same((title) => plain(exact(title))) ?? field.choices.find(({ value }) => value === text))?.value ?? fail(`không có trong các lựa chọn: ${field.choices.map((choice) => choice.title).join(", ")}`);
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
  const found = known?.find(cell) ?? [];
  if (found.length === 1) {
    return found[0];
  }
  return fail(found.length === 0 ? `không tìm thấy ${what} này` : `có ${found.length} ${what} cùng tên này`);
}

// Ô chọn nhiều có các tên cách nhau bằng dấu phẩy, chấm phẩy hoặc xuống dòng. Tên có sẵn dấu phẩy được nhận trước
function linksFrom(known, cell, what) {
  const found = [];
  for (const text of String(cell).split(/[;\n]/).map((part) => part.trim()).filter(Boolean)) {
    const parts = text.split(",");
    for (let at = 0; at < parts.length; ) {
      const last = parts.findLastIndex((_, end) => end >= at && known?.find(parts.slice(at, end + 1).join(",")).length > 0);
      const end = Math.max(last, at);
      found.push(linkFrom(known, parts.slice(at, end + 1).join(",").trim(), what));
      at = end + 1;
    }
  }
  return [...new Set(found)];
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
      return (field.many ? linksFrom : linkFrom)(known, cell, "dữ liệu");
    case "person":
      return (field.many ? linksFrom : linkFrom)(known, cell, "người");
    default:
      return textFrom(field, cell);
  }
}

export function fits(field, cell) {
  try {
    valueFrom(field, cell, null);
    return true;
  } catch {
    return false;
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

const bare = (title) => exact(title).replace(/\s*\([^)]*\)$/, "");

export function matched(fields, titles) {
  const given = titles.map(bare);
  const place = (test) => {
    const at = given.findIndex((title, index) => title !== "" && test(title, index));
    return at < 0 ? null : at;
  };
  const sure = fields.map((field) => place((title) => title === bare(field.title)));
  return fields.map((field, index) => {
    const names = [plain(bare(field.title)), field.name, field.name.replaceAll("_", " ")];
    return sure[index] ?? place((title, at) => !sure.includes(at) && names.includes(plain(title)));
  });
}
