// SPDX-License-Identifier: Apache-2.0
import { fromLocal } from "../../../shared/js/utils/format.js";
import { ordered } from "./formulas.js";
import { today } from "./moments.js";
import { periodOf, rangeOf } from "./periods.js";

const OPS = { "=": "eq", "!=": "neq", "<": "lt", "<=": "lte", ">": "gt", ">=": "gte", filled: "set", empty: "null" };
const KNOWN = new Set([...Object.values(OPS), "in", "out", "during"]);
const HOLDS = { eq: (order) => order === 0, lt: (order) => order < 0, lte: (order) => order <= 0, gt: (order) => order > 0, gte: (order) => order >= 0 };
const MANY = new Set(["list", "people", "links"]);

export const isMoment = (kind) => kind === "date" || kind === "datetime";

// Điều kiện của màn hình thành bộ ba tên trường, phép so sánh, giá trị
export function asked({ field, op = "=", value = null }, kind) {
  if (Array.isArray(value)) {
    return [field, op === "=" ? "in" : "out", value];
  }
  return op === "=" && isMoment(kind) && periodOf(value) ? [field, "during", value] : [field, OPS[op], value];
}

const startOf = (kind, day) => (kind === "datetime" ? fromLocal(`${day}T00:00`) : day);

// Thay hôm nay, tuần này và người đang xem bằng giá trị thật
export function resolved([name, op, value], kind, { me, day = today() }) {
  if (op === "during") {
    const [first, next] = rangeOf(value, day);
    return [
      [name, "gte", startOf(kind, first)],
      [name, "lt", startOf(kind, next)],
    ];
  }
  if (value === "me" && (kind === "person" || kind === "people")) {
    return [[name, op, me]];
  }
  if (value === "today" && kind === "date") {
    return [[name, op, day]];
  }
  return [[name, op, value === "now" && kind === "datetime" ? new Date().toISOString() : value]];
}

export function filtersOf(entity, limits) {
  return limits.flatMap((limit) => resolved(limit, entity.kindAt(limit[0]), { me: entity.person.id }));
}

export const limitsOf = (entity, conditions) => conditions.map((condition) => asked(condition, entity.kindAt(condition.field)));

export function holdsFilter(kind, cell, [, op, value]) {
  if (op === "null" || op === "set") {
    return (cell === null) === (op === "null");
  }
  if (MANY.has(kind)) {
    const chosen = (cell ?? []).map(String);
    const found = [value].flat().some((item) => chosen.includes(String(item)));
    return found === (op !== "neq" && op !== "out");
  }
  if (op === "in" || op === "out") {
    return (cell !== null && value.some((item) => String(item) === String(cell))) === (op === "in");
  }
  if (op === "neq" || op === "eq") {
    const same = cell !== null && (kind === "datetime" ? ordered(kind, cell, value) === 0 : String(cell) === String(value));
    return same === (op === "eq");
  }
  return cell !== null && HOLDS[op](ordered(kind, cell, kind === "number" ? Number(value) : value));
}

// Bộ lọc trong đường dẫn có dạng trường.phép.giá trị, ví dụ loai.in.phep,om
export function readLimit(entity, text) {
  const [name, op, ...rest] = text.split(".");
  const field = entity.shown(name);
  if (!field || !KNOWN.has(op) || (op === "during" && !periodOf(rest.join(".")))) {
    return null;
  }
  const value = rest.join(".");
  return [name, op, op === "null" || op === "set" ? null : op === "in" || op === "out" ? value.split(",") : value];
}

export const limitText = ([name, op, value]) => (value === null ? `${name}.${op}` : `${name}.${op}.${value}`);
