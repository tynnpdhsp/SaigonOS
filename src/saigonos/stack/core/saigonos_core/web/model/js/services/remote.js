// SPDX-License-Identifier: Apache-2.0
import { api, send } from "../../../shared/js/services/api.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { alias, kindOf, WHOLE } from "../utils/model.js";
import { pattern } from "../utils/text.js";

const COMMON = ["id", "owner", "owner_name", "created_at", "updated_at"];
const LOST = "Không tìm thấy dữ liệu này. Dữ liệu đã bị xóa hoặc tài khoản không được xem.";
const CHANGED = "Dữ liệu này vừa được sửa hoặc xóa ở nơi khác. Hãy mở lại trang rồi làm lại.";
const KEEP = { Prefer: "return=representation" };

function linked(model, entity) {
  const found = entity.fields
    .filter((field) => field.entity && model.entity(field.entity).can("read"))
    .map((field) => {
      const target = model.entity(field.entity);
      const source = target === entity ? field.name : `${target.name}!${entity.name}_${field.name}_ref`;
      return `${alias(field)}:${source}(${entity.columnsFor(field).join(",")})`;
    });
  if (entity.whole) {
    found.push(`${WHOLE}:${entity.whole.name}!${entity.name}_parent_ref(${["owner", ...entity.whole.naming].join(",")})`);
  }
  return found;
}

function queryOf(model, entity) {
  const own = entity.whole ? ["parent", "position"] : [];
  const columns = [...COMMON, ...own, ...entity.fields.map((field) => field.name), ...linked(model, entity)];
  return new URLSearchParams({ select: columns.join(",") });
}

function orderOf(model, entity, sort) {
  const name = sort?.replace(/^-/, "");
  const field = name && entity.field(name);
  if (!field) {
    return "id.desc";
  }
  const target = field.entity && model.entity(field.entity);
  const column = target?.can("read") ? `${alias(field)}(${target.label})` : name;
  return `${column}.${sort.startsWith("-") ? "desc" : "asc"}.nullslast,id.desc`;
}

export async function listRows(model, entity, { words, filters, sort, page, size }, signal) {
  const query = queryOf(model, entity);
  words.forEach((word) => query.append("search_text", `ilike.${pattern(word)}`));
  filters.forEach(([name, value]) => query.append(name, kindOf(entity.field(name)) === "list" ? `cs.{${value}}` : `eq.${value}`));
  query.set("order", orderOf(model, entity, sort));
  query.set("limit", String(size));
  query.set("offset", String((page - 1) * size));
  const path = `${BASE}api/${entity.name}?${query}`;
  const { reply, data } = await send(path, { headers: { Prefer: "count=exact" }, signal });
  return { rows: data, total: Number(reply.headers.get("Content-Range")?.split("/")[1] ?? data.length) };
}

export async function rowOf(model, entity, id, signal) {
  const query = queryOf(model, entity);
  query.set("id", `eq.${id}`);
  const [row] = await api(`${entity.name}?${query}`, { signal });
  if (!row) {
    throw new Error(LOST);
  }
  return row;
}

export function linesOf(model, entity, id, signal) {
  const query = queryOf(model, entity);
  query.set("parent", `eq.${id}`);
  query.set("order", "position,id");
  return api(`${entity.name}?${query}`, { signal });
}

export async function options(entity, typed, columns, signal) {
  const query = new URLSearchParams({ select: columns.join(","), limit: "20" });
  typed.split(/\s+/).filter(Boolean).forEach((word) => query.append("search_text", `ilike.${pattern(word)}`));
  query.set("order", [...new Set([entity.label, entity.code, "id"].filter(Boolean))].join(","));
  return api(`${entity.name}?${query}`, { signal });
}

const saveWhole = (entity, row, data, lines) =>
  api(`rpc/save_${entity.name}`, { method: "POST", json: { id: row?.id ?? null, seen: row?.updated_at ?? null, data, lines } });

export async function createRow(entity, values, lines) {
  if (entity.parts.length > 0) {
    return saveWhole(entity, null, values, lines);
  }
  const readable = entity.can("read");
  const rows = await api(`${entity.name}${readable ? "?select=id" : ""}`, {
    method: "POST",
    json: values,
    headers: readable ? KEEP : { Prefer: "return=minimal" },
  });
  return rows?.[0]?.id ?? null;
}

async function change(entity, row, method, json) {
  const query = new URLSearchParams({ select: "id", id: `eq.${row.id}`, updated_at: `eq.${row.updated_at}` });
  const rows = await api(`${entity.name}?${query}`, { method, json, headers: KEEP });
  if (rows.length === 0) {
    throw new Error(CHANGED);
  }
}

export async function updateRow(entity, row, values, lines) {
  await (entity.parts.length > 0 ? saveWhole(entity, row, values, lines) : change(entity, row, "PATCH", values));
}

export const deleteRow = (entity, row) => change(entity, row, "DELETE");
