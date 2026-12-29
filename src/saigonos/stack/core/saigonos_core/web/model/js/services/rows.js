// SPDX-License-Identifier: Apache-2.0
import { api, send } from "../../../shared/js/services/api.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { alias } from "../utils/model.js";
import { pattern } from "../utils/text.js";

export const PAGE_SIZE = 20;
const COMMON = ["id", "owner", "owner_name", "created_at", "updated_at"];
const LOST = "Không tìm thấy dữ liệu này. Dữ liệu đã bị xóa hoặc tài khoản không được xem.";
const CHANGED = "Dữ liệu này vừa được sửa hoặc xóa ở nơi khác. Hãy mở lại trang rồi làm lại.";

function linked(model, entity) {
  return entity.fields
    .filter((field) => field.entity && model.entity(field.entity).can("read"))
    .map((field) => {
      const target = model.entity(field.entity);
      const columns = target.label === "id" ? "id" : `id,${target.label}`;
      const source = target === entity ? field.name : `${target.name}!${entity.name}_${field.name}_ref`;
      return `${alias(field)}:${source}(${columns})`;
    });
}

function queryOf(model, entity) {
  const columns = [...COMMON, ...entity.fields.map((field) => field.name), ...linked(model, entity)];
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

export async function listRows(model, entity, { words = [], filters = [], sort = null, page = 1, size = PAGE_SIZE }, signal) {
  const query = queryOf(model, entity);
  words.forEach((word) => query.append("search_text", `ilike.${pattern(word)}`));
  filters.forEach(([name, value]) => query.append(name, `eq.${value}`));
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

export async function options(entity, typed, signal) {
  const query = new URLSearchParams({ select: entity.label === "id" ? "id" : `id,${entity.label}`, limit: "20" });
  typed.split(/\s+/).filter(Boolean).forEach((word) => query.append("search_text", `ilike.${pattern(word)}`));
  query.set("order", `${entity.label}.asc`);
  return api(`${entity.name}?${query}`, { signal });
}

export async function createRow(entity, values) {
  const readable = entity.can("read");
  const rows = await api(`${entity.name}${readable ? "?select=id" : ""}`, {
    method: "POST",
    json: values,
    headers: { Prefer: readable ? "return=representation" : "return=minimal" },
  });
  return rows?.[0]?.id ?? null;
}

async function change(entity, row, method, json) {
  const query = new URLSearchParams({ select: "id", id: `eq.${row.id}`, updated_at: `eq.${row.updated_at}` });
  const rows = await api(`${entity.name}?${query}`, { method, json, headers: { Prefer: "return=representation" } });
  if (rows.length === 0) {
    throw new Error(CHANGED);
  }
}

export const updateRow = (entity, row, values) => change(entity, row, "PATCH", values);
export const deleteRow = (entity, row) => change(entity, row, "DELETE");
