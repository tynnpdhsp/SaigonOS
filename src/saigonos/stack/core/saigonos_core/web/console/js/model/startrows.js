// SPDX-License-Identifier: Apache-2.0
import { rowFrom } from "../../../shared/js/sheets/rows.js";
import { isComputed } from "./types.js";

const NOT_GIVEN = new Set(["reference", "person", "file"]);

export function startingRows(entity, places, sheet) {
  const columns = entity.fields
    .filter((field) => !isComputed(field) && !NOT_GIVEN.has(field.type))
    .map((field) => ({ field, at: places[field.name] ?? null, known: null, fallback: field.default ?? null }));
  const given = columns.filter(({ at }) => at !== null);
  const seen = Object.fromEntries(given.filter(({ field }) => field.unique).map(({ field }) => [field.name, new Map()]));
  const rows = [];
  const left = [];
  for (const [line, cells] of sheet) {
    const { values, problems } = rowFrom(columns, cells);
    for (const { field } of given.filter(({ field: { name } }) => seen[name]?.has(values[name]))) {
      problems.push(`${field.title}: trùng với dòng ${seen[field.name].get(values[field.name])}`);
    }
    if (problems.length > 0) {
      left.push({ line, problems });
      continue;
    }
    Object.entries(seen).forEach(([name, lines]) => values[name] !== null && lines.set(values[name], line));
    rows.push(Object.fromEntries(given.filter(({ field, at }) => (cells[at] ?? null) !== null && values[field.name] !== null).map(({ field }) => [field.name, values[field.name]])));
  }
  return { rows, left };
}
