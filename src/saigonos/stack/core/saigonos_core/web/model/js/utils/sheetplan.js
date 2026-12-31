// SPDX-License-Identifier: Apache-2.0
import { matched, rowFrom, valueFrom } from "../../../shared/js/sheets/rows.js";
import { importable } from "./cells.js";
import { isComputed } from "./model.js";

const CODE_EACH_YEAR = ":year}";
const isBlank = (cell) => cell === null || cell === undefined || cell === "";
const shown = (cell) => String(cell).trim();

// Trường không trùng nhận ra được dòng đang có, kể cả mã tự tăng
export const keysOf = (entity) =>
  entity.can("update") ? entity.fields.filter((field) => (field.unique && importable(entity).includes(field)) || (field.type === "code" && !field.pattern.includes(CODE_EACH_YEAR))) : [];

export const mayImport = (entity) => entity.can("create") || keysOf(entity).length > 0;

// Các dòng con trong file thay cho dòng đang có, nên bảng con có trường người nhập không được xem thì không nhập được,
// để không làm mất giá trị mà họ không thấy
export const partsIn = (entity) => entity.lines.filter((part) => part.all.every((field) => isComputed(field) || part.sees(field)));

// Các trường ghép được với cột của file: trường của bảng, mã dùng để nhận ra dòng, rồi tới trường của bảng con
export function targetsOf(entity) {
  const own = [...keysOf(entity).filter((field) => field.type === "code"), ...importable(entity)].map((field) => ({ entity, field, part: null, title: field.title }));
  const inner = partsIn(entity).flatMap((part) => importable(part).map((field) => ({ entity: part, field, part: part.name, title: `${part.title}: ${field.title}` })));
  return [...own, ...inner];
}

// Tên có kèm tên bảng con được ghép trước, rồi mới tới tên trường không kèm
export function matchedTargets(targets, titles) {
  const sure = matched(targets.map(({ field, title }) => ({ name: field.name, title })), titles);
  const used = new Set(sure);
  const free = titles.map((title, at) => (used.has(at) ? "" : title));
  const plain = matched(targets.map(({ field }) => field), free);
  return targets.map(({ part }, index) => sure[index] ?? (part && !used.has(plain[index]) ? plain[index] : null));
}

// Các dòng liền nhau thuộc một dòng cha khi ô của dòng cha để trống hoặc lặp lại đúng giá trị nhận ra dòng
export function groupsOf(rows, targets, places, key) {
  const own = targets.flatMap((target, index) => (target.part === null && places[index] !== null ? [places[index]] : []));
  const keyAt = key === null ? null : places[targets.findIndex((target) => target.part === null && target.field.name === key)];
  const groups = [];
  for (const row of rows) {
    const last = groups.at(-1);
    const same = last && targets.some(({ part }) => part) && (own.every((at) => isBlank(row.cells[at])) || (keyAt !== null && !isBlank(row.cells[keyAt]) && shown(row.cells[keyAt]) === shown(last.cells[keyAt] ?? "")));
    if (same) {
      last.rows.push(row);
    } else {
      groups.push({ line: row.line, cells: row.cells, rows: [row] });
    }
  }
  return groups;
}

export function keyValueOf(target, cell, known) {
  if (isBlank(cell)) {
    return { value: null };
  }
  if (target.field.type === "code") {
    return { value: shown(cell) };
  }
  try {
    return { value: valueFrom(target.field, cell, known) };
  } catch (error) {
    return { value: null, problem: `${target.field.title}: "${cell}" ${error.message}` };
  }
}

function linesFrom(rows, readers) {
  const lines = {};
  const problems = [];
  for (const { line, cells } of rows) {
    for (const [part, columns] of Map.groupBy(readers.filter((item) => item.part), (item) => item.part)) {
      if (columns.some(({ at }) => at !== null && !isBlank(cells[at]))) {
        const found = rowFrom(columns, cells);
        (lines[part] ??= []).push(found.values);
        problems.push(...found.problems.map((text) => (rows.length > 1 ? `Dòng ${line}, ${text}` : text)));
      }
    }
  }
  return { lines, problems };
}

// Dòng đang có thì chỉ đổi các ô có giá trị, dòng mới thì điền đủ mọi trường
export function itemFrom(group, readers, { key, value, row }) {
  const own = readers.filter((item) => item.part === null && item.field.type !== "code");
  const given = row ? own.filter(({ at, field }) => at !== null && !isBlank(group.cells[at]) && field.name !== key) : own;
  const main = rowFrom(given, group.cells);
  const { lines, problems } = linesFrom(group.rows, readers);
  return {
    item: { key: value, data: main.values, ...(Object.keys(lines).length > 0 ? { lines } : {}) },
    problems: [...main.problems, ...problems],
  };
}
