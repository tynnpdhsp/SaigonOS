// SPDX-License-Identifier: Apache-2.0
import { eachOf } from "../utils/groups.js";
import { nameOf } from "../utils/model.js";
import { figures, listRows } from "./rows.js";

const NAMED = 200;

async function rowNames(model, entity, field, keys, signal) {
  const target = model.entity(field.entity);
  const wanted = keys.filter((key) => key !== null);
  if (wanted.length === 0 || !target.can("read")) {
    return {};
  }
  const { rows } = await listRows(model, target, { filters: [["id", "in", wanted.slice(0, NAMED)]], size: NAMED }, signal);
  return Object.fromEntries(rows.map((row) => [row.id, target.nameOf(row)]));
}

// Số liệu theo từng nhóm, kèm tên của người hoặc dòng tạo ra nhóm
export async function grouped(model, entity, { words = [], filters = [], by, take = [{ take: "count" }] }, signal) {
  const sides = by.map((side) => ({ field: side.field, ...(eachOf(entity, side) ? { each: eachOf(entity, side) } : {}) }));
  const people = sides.map(({ field }) => entity.shown(field)).filter((field) => field.type === "person");
  const asked = [...take, ...people.map((field) => ({ take: "max", field: nameOf(field) }))];
  const rows = await figures(entity, { words, filters, by: sides, take: asked }, signal);
  const groups = rows.map((row) => ({ keys: row.slice(0, sides.length), values: row.slice(sides.length, sides.length + take.length) }));
  const names = await Promise.all(
    sides.map((side, place) => {
      const field = entity.shown(side.field);
      if (field.type === "person") {
        const at = sides.length + take.length + people.indexOf(field);
        return Object.fromEntries(rows.map((row) => [row[place], row[at]]));
      }
      return field.entity ? rowNames(model, entity, field, [...new Set(rows.map((row) => row[place]))], signal) : {};
    }),
  );
  return { groups, names };
}

export async function totalOf(entity, { words = [], filters = [], take }, signal) {
  const [row] = await figures(entity, { words, filters, take }, signal);
  return row;
}
