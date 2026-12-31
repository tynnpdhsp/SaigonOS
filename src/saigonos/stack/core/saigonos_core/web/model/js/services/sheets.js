// SPDX-License-Identifier: Apache-2.0
import { Names } from "../../../shared/js/sheets/rows.js";
import { columnOf, sheetColumns } from "../utils/cells.js";
import { defaultOf } from "../utils/moments.js";
import { partsIn, targetsOf } from "../utils/sheetplan.js";
import { linesOf, listRows, people, sendRows } from "./rows.js";

const PAGE = 500;
const BATCH = 200;
const LARGEST = 10_000;
const LONGEST = 4000;
const MOST_NAMES = 1000;

export async function exportedRows(model, entity, asked, signal) {
  const columns = sheetColumns(model, entity);
  const found = [];
  for (let page = 1, total = 1; found.length < Math.min(total, LARGEST); page += 1) {
    const part = await listRows(model, entity, { ...asked, page, size: PAGE }, signal);
    total = part.total;
    found.push(...part.rows);
    if (part.rows.length === 0) {
      break;
    }
  }
  return { columns, rows: found.map((row) => columns.map((column) => column.read(row))) };
}

export function sheetRows(model, entity, rows) {
  const columns = sheetColumns(model, entity);
  return { columns, rows: rows.map((row) => columns.map((column) => column.read(row))) };
}

async function namesOf(model, entity, field, signal) {
  const found = new Names();
  if (field.type === "person") {
    (await people(entity, field, "", signal, MOST_NAMES)).forEach((person) => found.add(person.full_name, person.id));
    return found;
  }
  const target = model.entity(field.entity);
  for (let page = 1, total = 1; (page - 1) * PAGE < Math.min(total, LARGEST); page += 1) {
    const part = await listRows(model, target, { page, size: PAGE }, signal);
    total = part.total;
    for (const row of part.rows) {
      found.add(target.nameOf(row), row.id);
      found.add(target.codeOf(row), row.id);
    }
  }
  return found;
}

const NAMED = new Set(["reference", "person"]);

export async function readTargets(model, targets, places, signal) {
  return Promise.all(
    targets.map(async ({ entity, field, part }, index) => ({
      field,
      part,
      at: places[index],
      fallback: defaultOf(field, entity.person),
      known: places[index] !== null && NAMED.has(field.type) ? await namesOf(model, entity, field, signal) : null,
    })),
  );
}

const batches = (items) => Array.from({ length: Math.ceil(items.length / BATCH) }, (_, index) => items.slice(index * BATCH, (index + 1) * BATCH));

// Các giá trị cần tìm nằm trên địa chỉ của lời gọi, mà cổng API từ chối địa chỉ quá dài
function packed(values) {
  const found = [];
  let left = 0;
  for (const value of values) {
    const length = encodeURIComponent(`"${value}",`).length;
    if (left < length || found.at(-1).length === BATCH) {
      found.push([]);
      left = Math.max(LONGEST, length);
    }
    found.at(-1).push(value);
    left -= length;
  }
  return found;
}

// Các dòng đang có, tìm theo giá trị không trùng của chúng
export async function rowsByKey(model, entity, key, values, signal) {
  const found = await Promise.all(packed([...new Set(values)]).map((part) => listRows(model, entity, { filters: [[key, "in", part]], size: part.length }, signal)));
  return new Map(found.flatMap(({ rows }) => rows).map((row) => [String(row[key]), row]));
}

// Đứt mạng giữa chừng thì các dòng chưa gửi được báo lại, dòng đã nhập vẫn giữ
export async function importRows(entity, key, items, told) {
  const results = [];
  for (const part of batches(items)) {
    try {
      results.push(...(await sendRows(entity, key, part)));
    } catch (error) {
      if (results.length === 0) {
        throw error;
      }
      return [...results, ...items.slice(results.length).map(() => ({ code: "", message: error.message }))];
    }
    told(results.length);
  }
  return results;
}

// Dữ liệu đang có, xếp cột đúng như trang nhập đọc lại. Ô của dòng cha chỉ điền ở dòng đầu
export async function currentSheet(model, entity, most, signal) {
  const targets = targetsOf(entity);
  const columns = targets.map(({ field, title }) => columnOf(model, field, title));
  const sheet = [];
  for (let page = 1, total = 1; (page - 1) * PAGE < total && sheet.length < most; page += 1) {
    const found = await listRows(model, entity, { page, size: PAGE }, signal);
    total = found.total;
    const ids = found.rows.map((row) => row.id);
    const lines = new Map(await Promise.all(partsIn(entity).map(async (part) => [part.name, Map.groupBy(ids.length > 0 ? await linesOf(model, part, ids, signal) : [], (line) => line.parent)])));
    for (const row of found.rows) {
      const height = Math.max(1, ...[...lines.values()].map((all) => all.get(row.id)?.length ?? 0));
      for (let index = 0; index < height; index += 1) {
        const sourceOf = (part) => (part === null ? (index === 0 ? row : null) : lines.get(part).get(row.id)?.[index]);
        sheet.push(targets.map(({ part }, at) => (sourceOf(part) ? columns[at].read(sourceOf(part)) : null)));
      }
    }
  }
  return { columns, rows: sheet.slice(0, most) };
}
