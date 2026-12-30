// SPDX-License-Identifier: Apache-2.0
import { ApiError } from "../../../shared/js/services/api.js";
import { Names } from "../../../shared/js/sheets/rows.js";
import { sheetColumns } from "../utils/cells.js";
import { defaultOf } from "../utils/moments.js";
import { addRows, listRows, people } from "./rows.js";

const PAGE = 500;
const BATCH = 200;
const LARGEST = 10_000;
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

export async function readColumns(model, entity, fields, places, signal) {
  return Promise.all(
    fields.map(async (field, index) => ({
      field,
      at: places[index],
      fallback: defaultOf(field, entity.person),
      known: places[index] !== null && (field.type === "reference" || field.type === "person") ? await namesOf(model, entity, field, signal) : null,
    })),
  );
}

async function send(entity, rows, refused) {
  try {
    await addRows(entity, rows.map(({ values }) => values));
    return rows.length;
  } catch (error) {
    if (!(error instanceof ApiError) || error.status === 0 || error.status >= 500) {
      throw error;
    }
    if (rows.length === 1) {
      refused.push({ ...rows[0], error });
      return 0;
    }
    const half = Math.ceil(rows.length / 2);
    return (await send(entity, rows.slice(0, half), refused)) + (await send(entity, rows.slice(half), refused));
  }
}

export async function importRows(entity, rows, told) {
  const refused = [];
  let done = 0;
  for (let at = 0; at < rows.length; at += BATCH) {
    done += await send(entity, rows.slice(at, at + BATCH), refused);
    told(Math.min(at + BATCH, rows.length));
  }
  return { done, refused };
}

