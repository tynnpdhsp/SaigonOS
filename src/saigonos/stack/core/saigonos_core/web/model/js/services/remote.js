// SPDX-License-Identifier: Apache-2.0
import { api, call, send } from "../../../shared/js/services/api.js";
import { plain } from "../../../shared/js/utils/names.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { STATE } from "../utils/flow.js";
import { alias, isMany, kindOf, nameOf, WHOLE } from "../utils/model.js";
import { pattern } from "../utils/text.js";

const COMMON = ["id", "owner", "owner_name", "owner_unit", "created_at", "updated_at"];
const FILES = "/core/files";
const LOST = "Không tìm thấy dữ liệu này. Dữ liệu đã bị xóa hoặc tài khoản không được xem.";
const CHANGED = "Dữ liệu này vừa được sửa hoặc xóa ở nơi khác. Hãy mở lại trang rồi làm lại.";
const KEEP = { Prefer: "return=representation" };

const PAGE = 200;
const FLOW = [STATE, "state_at", "due_at"];
const SOONEST = "due_at.asc.nullslast,state_at.asc,id.asc";

const isList = (field) => Boolean(field) && (kindOf(field) === "list" || isMany(field));
const inList = (values) => values.map((value) => `"${String(value).replace(/["\\]/g, "\\$&")}"`).join(",");

export function limitQuery(entity, [name, op, value]) {
  if (op === "null" || op === "set") {
    return [name, op === "null" ? "is.null" : "not.is.null"];
  }
  if (op === "out") {
    return ["or", isList(entity.field(name)) ? `(${name}.is.null,${name}.not.ov.{${value.join(",")}})` : `(${name}.is.null,${name}.not.in.(${inList(value)}))`];
  }
  if (!isList(entity.field(name))) {
    return [name, op === "in" ? `in.(${inList(value)})` : `${op === "neq" ? "isdistinct" : op}.${value}`];
  }
  if (op === "neq") {
    return ["or", `(${name}.is.null,${name}.not.cs.{${value}})`];
  }
  return [name, op === "in" ? `ov.{${value.join(",")}}` : `cs.{${value}}`];
}

// PostgREST không ghép được trường nhiều dòng, trường bị che ở view và liên kết của một view tới chính nó
const isApart = (model, entity, field) => field.many || (entity.source !== entity.name && (field.viewers.length > 0 || field.entity === entity.name));

const linkFields = (model, entity) => entity.fields.filter((field) => field.entity && model.entity(field.entity).can("read"));

function linked(model, entity) {
  const found = linkFields(model, entity)
    .filter((field) => !isApart(model, entity, field))
    .map((field) => {
      const target = model.entity(field.entity);
      const source = target === entity ? field.name : `${target.source}!${entity.name}_${field.name}_ref`;
      return `${alias(field)}:${source}(${entity.columnsFor(field).join(",")})`;
    });
  if (entity.whole) {
    const columns = ["owner", ...(entity.whole.flow ? [STATE] : []), ...entity.whole.naming];
    found.push(`${WHOLE}:${entity.whole.source}!${entity.name}_parent_ref(${columns.join(",")})`);
  }
  return found;
}

function queryOf(model, entity) {
  const own = entity.whole ? ["parent", "position"] : entity.flow ? FLOW : [];
  const names = entity.fields.flatMap((field) => (field.type === "person" ? [field.name, nameOf(field)] : [field.name]));
  const columns = [...COMMON, ...own, ...names, ...linked(model, entity)];
  return new URLSearchParams({ select: columns.join(",") });
}

export function orderOf(model, entity, sort) {
  const parts = sort.map((item) => {
    const name = item.replace(/^-/, "");
    const field = entity.shown(name);
    const target = field.entity && !isApart(model, entity, field) && model.entity(field.entity);
    const column = target && target.can("read") ? `${alias(field)}(${target.label})` : field.type === "person" ? nameOf(field) : name;
    return `${column}.${item.startsWith("-") ? "desc" : "asc"}.nullslast`;
  });
  return [...parts, "id.desc"].join(",");
}

async function chosenRows(target, ids, columns, signal) {
  const pages = Array.from({ length: Math.ceil(ids.length / PAGE) }, (_, page) => ids.slice(page * PAGE, (page + 1) * PAGE));
  const found = await Promise.all(pages.map((page) => api(`${target.source}?${new URLSearchParams({ select: columns.join(","), id: `in.(${page.join(",")})` })}`, { signal })));
  return new Map(found.flat().map((row) => [row.id, row]));
}

async function withLinks(model, entity, rows, signal) {
  const fields = linkFields(model, entity).filter((field) => isApart(model, entity, field));
  const found = await Promise.all(fields.map((field) => chosenRows(model.entity(field.entity), [...new Set(rows.flatMap((row) => row[field.name] ?? []))], entity.columnsFor(field), signal)));
  const chosen = (row, field, at) => [row[field.name] ?? []].flat().map((id) => found[at].get(id)).filter(Boolean);
  return rows.map((row) => ({ ...row, ...Object.fromEntries(fields.map((field, at) => [alias(field), field.many ? chosen(row, field, at) : (chosen(row, field, at)[0] ?? null)])) }));
}

async function withWaited(entity, rows, signal) {
  if (rows.length === 0) {
    return rows;
  }
  const found = await api(`rpc/waited_${entity.name}`, { method: "POST", json: { items: rows.map((row) => row.id) }, signal });
  const names = new Map(found.map((item) => [item.id, item.names]));
  return rows.map((row) => ({ ...row, waiting_for: names.get(row.id) ?? null }));
}

export async function listRows(model, entity, { words, filters, sort, page, size, waiting, watched }, signal) {
  const query = queryOf(model, entity);
  if (watched) {
    query.set(STATE, `not.in.(${entity.flow.states.filter((state) => state.end).map((state) => state.name).join(",")})`);
  }
  words.forEach((word) => query.append("search_text", `ilike.${pattern(word)}`));
  filters.forEach((filter) => query.append(...limitQuery(entity, filter)));
  query.set("order", waiting || watched ? SOONEST : orderOf(model, entity, sort));
  query.set("limit", String(size));
  query.set("offset", String((page - 1) * size));
  const path = `${BASE}api/${waiting ? `rpc/waiting_${entity.name}` : entity.source}?${query}`;
  const { reply, data } = await send(path, { headers: { Prefer: "count=exact" }, signal });
  const rows = await withLinks(model, entity, data, signal);
  return { rows: watched ? await withWaited(entity, rows, signal) : rows, total: Number(reply.headers.get("Content-Range")?.split("/")[1] ?? data.length) };
}

export const figures = (entity, { words, filters, by, take }, signal) =>
  api(`rpc/figures_${entity.name}`, {
    method: "POST",
    json: { ask: { words: words.map(plain), where: filters.map(([field, op, value]) => ({ field, op, value })), by, take } },
    signal,
  });

export async function rowOf(model, entity, id, signal) {
  const query = queryOf(model, entity);
  query.set("id", `eq.${id}`);
  const [row] = await withLinks(model, entity, await api(`${entity.source}?${query}`, { signal }), signal);
  if (!row) {
    throw new Error(LOST);
  }
  return row;
}

export async function linesOf(model, entity, id, signal) {
  const query = queryOf(model, entity);
  query.set("parent", Array.isArray(id) ? `in.(${id.join(",")})` : `eq.${id}`);
  query.set("order", "position,id");
  return withLinks(model, entity, await api(`${entity.source}?${query}`, { signal }), signal);
}

export async function options(entity, typed, columns, signal) {
  const query = new URLSearchParams({ select: columns.join(","), limit: "20" });
  typed.split(/\s+/).filter(Boolean).forEach((word) => query.append("search_text", `ilike.${pattern(word)}`));
  query.set("order", [...new Set([entity.label, entity.code, "id"].filter(Boolean))].join(","));
  return api(`${entity.source}?${query}`, { signal });
}

export function people(entity, field, typed, signal, most) {
  return api(`rpc/people_${entity.name}_${field.name}?${new URLSearchParams({ q: typed, most: String(most) })}`, { signal });
}

export const colleagues = (typed, signal) => call(`/core/people?${new URLSearchParams({ q: typed })}`, { signal });

const commentsPath = (entity, id) => `/core/rows/${entity.name}/${id}/comments`;
export const commentsOf = (entity, id, signal) => call(commentsPath(entity, id), { signal });
export const addComment = (entity, id, { files, ...comment }) => call(commentsPath(entity, id), { method: "POST", json: { ...comment, files: files.map((file) => file.id) } });
export const dropComment = (entity, { id }) => call(`/core/comments/${id}`, { method: "DELETE" });

export const delegationsOf = (signal) => call("/core/delegations", { signal });
export const addDelegation = (wanted) => call("/core/delegations", { method: "POST", json: wanted });
export const endDelegation = (id) => call(`/core/delegations/${id}`, { method: "DELETE" });

export const noticesOf = (limit) => call(`/core/notifications?limit=${limit}`);
export const readNotice = ({ id }) => call(`/core/notifications/${id}/read`, { method: "POST" });
export const readAll = () => call("/core/notifications/read-all", { method: "POST" });

export const historyOf = (entity, id, signal) => api(`rpc/history_${entity.name}?item=${id}`, { signal });

export const turnsOf = (entity, id, signal) => api(`rpc/turns_${entity.name}?item=${id}`, { signal });
export const stepsOf = (entity, id, signal) => api(`rpc/steps_${entity.name}?item=${id}`, { signal });

export const act = (entity, row, action, { note = null, data = null, person = null } = {}) =>
  api(`rpc/act_${entity.name}`, { method: "POST", json: { item: row.id, action, seen: row.updated_at, note, data, person } });

export const pass = (entity, row, person, note) => api(`rpc/pass_${entity.name}`, { method: "POST", json: { item: row.id, person, note } });

export async function uploadFile({ name, type, size, content }) {
  const declared = await call(FILES, { method: "POST", json: { name, type, size } });
  await call(new URL(declared.upload_url).pathname, { method: "PUT", content });
  return { id: declared.id, name: declared.name, type, size };
}

export const fileUrl = async ({ id }) => (await call(`${FILES}/${id}/download-url`, { method: "POST" })).download_url;

export const importRows = (entity, key, items) => api(`rpc/import_${entity.name}`, { method: "POST", json: { key, items } });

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

export const patchRow = (entity, row, values) => change(entity, row, "PATCH", values);
export const deleteRow = (entity, row) => change(entity, row, "DELETE");

export async function deletedRows(entity, page, size, signal) {
  const query = new URLSearchParams({ order: "deleted_at.desc,item.desc", limit: String(size), offset: String((page - 1) * size) });
  const { reply, data } = await send(`${BASE}api/rpc/deleted_${entity.name}?${query}`, { headers: { Prefer: "count=exact" }, signal });
  return { rows: data, total: Number(reply.headers.get("Content-Range")?.split("/")[1] ?? data.length) };
}

export const restoreRow = (entity, { item }) => api(`rpc/restore_${entity.name}`, { method: "POST", json: { item } });

export const screensOf = () => call("/core/screens");
export const keepScreen = (place, settings) => call(`/core/screens/${place}`, { method: "PUT", json: settings });
