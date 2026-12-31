// SPDX-License-Identifier: Apache-2.0
import { ordered } from "./formulas.js";
import { today } from "./moments.js";

const HOLDS = {
  "=": (order) => order === 0,
  "!=": (order) => order !== 0,
  "<": (order) => order < 0,
  "<=": (order) => order <= 0,
  ">": (order) => order > 0,
  ">=": (order) => order >= 0,
};
const LISTED = new Set(["list", "people", "links"]);
const NOW = { date: ["today", today], datetime: ["now", () => new Date().toISOString()] };

function wanted(condition, kind, { valueOf, me = null }) {
  if (condition.other !== undefined) {
    return valueOf(condition.other) ?? null;
  }
  if (kind === "person" || kind === "people") {
    return me;
  }
  const [word, read] = NOW[kind] ?? [];
  return condition.value === word ? read() : condition.value;
}

export function holds(condition, row, unknown = false) {
  const { kindOf, valueOf } = row;
  const value = valueOf(condition.field) ?? null;
  if (condition.op === "filled" || condition.op === "empty") {
    return (value === null) === (condition.op === "empty");
  }
  const kind = kindOf(condition.field);
  if (Array.isArray(condition.value)) {
    if (value === null && kind !== "list") {
      return condition.op === "!=" || unknown;
    }
    return [value ?? []].flat().some((item) => condition.value.includes(item)) === (condition.op === "=");
  }
  const second = wanted(condition, kind, row);
  if (LISTED.has(kind)) {
    return (value ?? []).includes(second) === (condition.op === "=");
  }
  if (value === null || second === null) {
    return !unknown && condition.op === "!=" ? value !== second : unknown;
  }
  return HOLDS[condition.op](ordered(kind, value, second));
}

export const allHold = (conditions, row, unknown = false) => conditions.every((condition) => holds(condition, row, unknown));
