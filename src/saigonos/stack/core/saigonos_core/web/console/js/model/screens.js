// SPDX-License-Identifier: Apache-2.0
import { freeName, inner } from "../../../shared/js/utils/names.js";
import { partsFor, renameView, tidyPages, tidyScreen } from "./follow.js";
import { isComputed, kindOf, MAKER, NAMING, stateField, TAKES, typeOf } from "./types.js";

const NAME = { length: 26, fallback: "man_hinh" };
const GROUPED = new Set(["choice", "boolean", "reference", "person", "text", "integer", "date", "datetime"]);
const UNSORTED = new Set(["file", "multi_choice", "long_text"]);
const FIRST_COLUMNS = 5;

export const VIEW_LIMIT = 20;
export const COLUMN_LIMIT = 20;
export const SORT_LIMIT = 3;
export const TAB_LIMIT = 6;
export const MADE = [
  { name: "owner_unit", title: "Đơn vị của người tạo", type: "text" },
  { name: "created_at", title: "Lúc tạo", type: "datetime" },
  { name: "updated_at", title: "Lúc sửa", type: "datetime" },
];
export const FLOWING = [
  { name: "due_at", title: "Hạn xử lý", type: "datetime" },
  { name: "state_at", title: "Lúc tới trạng thái", type: "datetime" },
];
export const EACH = [
  { value: "day", title: "Từng ngày" },
  { value: "week", title: "Từng tuần" },
  { value: "month", title: "Từng tháng" },
  { value: "quarter", title: "Từng quý" },
  { value: "year", title: "Từng năm" },
];
export const PARTS = {
  fields: "Các trường",
  lines: "Các dòng con",
  links: "Dòng liên quan ở bảng khác",
  comments: "Trao đổi",
  steps: "Quá trình xử lý",
  history: "Lịch sử thay đổi",
};

export const columnsOf = (entity) => [...(entity.workflow ? [stateField(entity)] : []), ...entity.fields.filter((field) => field.title), MAKER, ...MADE, ...(entity.workflow ? FLOWING : [])];
export const columnOf = (entity, name) => columnsOf(entity).find((field) => field.name === name);

const groupsBy = (entity, field, kinds) => !field.many && GROUPED.has(isComputed(field) ? kindOf(entity, field, kinds) : typeOf(field));
export const isDay = (entity, field, kinds) => ["date", "datetime"].includes(kindOf(entity, field, kinds));
export const groupable = (entity, kinds) => columnsOf(entity).filter((field) => groupsBy(entity, field, kinds));
export const dated = (entity, kinds) => columnsOf(entity).filter((field) => isDay(entity, field, kinds));
export const numeric = (entity, kinds) => columnsOf(entity).filter((field) => kindOf(entity, field, kinds) === "number");
export const sortable = (entity) => columnsOf(entity).filter((field) => !UNSORTED.has(typeOf(field)) && !field.many);
export const boardable = (entity) => columnsOf(entity).filter((field) => typeOf(field) === "choice");
export const pictured = (entity) => entity.fields.filter((field) => field.title && typeOf(field) === "file");
export const nameable = (entity) => columnsOf(entity).filter((field) => typeOf(field) !== "file");

export const VIEW_KINDS = [
  { kind: "list", title: "Danh sách", about: "Bảng các dòng, có lọc, sắp xếp, gom nhóm và dòng tổng", fits: () => true },
  { kind: "board", title: "Bảng Kanban", about: "Mỗi cột là một trạng thái, kéo thẻ để chuyển", fits: (entity) => boardable(entity).length > 0, lacks: "Cần quy trình hoặc một trường chọn một." },
  { kind: "calendar", title: "Lịch", about: "Xếp các dòng theo ngày, xem theo tháng hoặc tuần", fits: () => true },
  { kind: "gallery", title: "Lưới ảnh", about: "Ảnh lớn kèm vài thông tin của mỗi dòng", fits: (entity) => pictured(entity).length > 0, lacks: "Cần một trường file đính kèm." },
  { kind: "report", title: "Báo cáo", about: "Đếm hoặc cộng theo hai chiều, ví dụ theo phòng và theo tháng", fits: () => true },
];
export const kindTitle = (kind = "list") => VIEW_KINDS.find((item) => item.kind === kind).title;

const labelOf = (entity) => entity.label ?? entity.fields.find((field) => NAMING.has(typeOf(field)) && !field.format)?.name;

// Các cột mà danh sách hiện khi chưa chọn cột nào
export function firstColumns(entity) {
  const label = labelOf(entity);
  const own = entity.fields.filter((field) => field.title && field.name !== label && typeOf(field) !== "long_text").map((field) => field.name);
  return [...(entity.workflow ? ["state"] : []), ...own].slice(0, FIRST_COLUMNS);
}

const ownDays = (entity, kinds) => entity.fields.filter((field) => field.title && isDay(entity, field, kinds));

function untilFor(entity, start, kinds) {
  const days = ownDays(entity, kinds);
  const next = days[days.findIndex((field) => field.name === start) + 1];
  return next && typeOf(next) === typeOf(columnOf(entity, start)) && /(?:đến|tới|kết thúc|trả|xong)/iu.test(next.title) ? next.name : undefined;
}

export function firstParts(entity, kind, kinds = {}) {
  if (kind === "board") {
    return { by: { field: boardable(entity)[0].name } };
  }
  if (kind === "calendar") {
    const start = (ownDays(entity, kinds)[0] ?? MADE[1]).name;
    const [color] = boardable(entity);
    return { date: start, until: untilFor(entity, start, kinds), by: color && { field: color.name } };
  }
  if (kind === "gallery") {
    return { image: pictured(entity)[0].name };
  }
  if (kind === "report") {
    const day = ownDays(entity, kinds)[0];
    const side = groupable(entity, kinds).find((field) => ["choice", "reference", "person"].includes(typeOf(field))) ?? MAKER;
    return { by: { field: side.name }, split: { field: day?.name ?? "created_at", each: "month" }, date: day?.name };
  }
  return {};
}

const OPTIONS = {
  list: ["columns", "sort", "by", "totals", "edit"],
  board: ["label", "columns", "sort", "by"],
  calendar: ["label", "columns", "by", "date", "until"],
  gallery: ["label", "columns", "sort", "image"],
  report: ["by", "split", "take", "field", "date"],
};
const SHARED = ["name", "title", "kind", "roles", "where"];

export function startTitle(entity, kind, parts) {
  if (kind === "board") {
    return `Theo ${inner(columnOf(entity, parts.by.field).title)}`;
  }
  return { list: "Danh sách", calendar: "Lịch", gallery: "Ảnh", report: "Báo cáo" }[kind];
}

const namesOf = (views, except) => views.filter((view) => view !== except).map((view) => view.name);
const takenNames = (entity, live, except) => [...namesOf(entity.views ?? [], except), ...namesOf(live?.views ?? [])];

function freeTitle(entity, title) {
  const used = new Set((entity.views ?? []).map((view) => view.title));
  let found = title;
  for (let number = 2; used.has(found); number += 1) {
    found = `${title} ${number}`;
  }
  return found;
}

function made(entity, live, kind, kinds) {
  const parts = firstParts(entity, kind, kinds);
  const title = freeTitle(entity, startTitle(entity, kind, parts));
  const view = { name: freeName(title, { ...NAME, taken: takenNames(entity, live) }), title, kind, ...parts };
  tidyView(view);
  return view;
}

// Bảng chưa khai màn hình nào vẫn có một danh sách, nên danh sách đó được khai cùng màn hình đầu tiên
export function addView(entity, live, kind, kinds = {}) {
  entity.views ??= [];
  if (entity.views.length === 0 && kind !== "list") {
    entity.views.push(made(entity, live, "list", kinds));
  }
  const view = made(entity, live, kind, kinds);
  entity.views.push(view);
  return view;
}

export function retitleView(manifest, entity, live, view, title) {
  view.title = title;
  if (live?.views?.some((item) => item.name === view.name)) {
    return;
  }
  const old = view.name;
  view.name = freeName(title, { ...NAME, taken: takenNames(entity, live, view).filter((name) => name !== old) });
  renameView(manifest, entity, old, view.name);
}

export function rekindView(entity, view, kind, kinds = {}) {
  const kept = [...SHARED, ...OPTIONS[kind]];
  const first = firstParts(entity, kind, kinds);
  for (const key of Object.keys(view).filter((name) => !kept.includes(name))) {
    delete view[key];
  }
  if (view.by && !(kind === "list" || kind === "report") && !boardable(entity).some((field) => field.name === view.by.field)) {
    delete view.by;
  }
  view.kind = kind;
  Object.entries(first).forEach(([key, value]) => (view[key] ??= value));
  tidyView(view);
}

export function dropView(manifest, entity, view) {
  entity.views = entity.views.filter((item) => item !== view);
  tidyPages(manifest);
}

export function tidyView(view) {
  tidyScreen(view);
  if (view.kind === "list") {
    delete view.kind;
  }
}

export function setSide(item, key, field, entity, kinds) {
  if (!field) {
    delete item[key];
    return;
  }
  item[key] = { field, ...(isDay(entity, columnOf(entity, field), kinds) ? { each: item[key]?.each ?? "month" } : {}) };
}

export function setTake(item, take, entity, kinds) {
  item.take = take;
  if (take !== "count" && !item.field) {
    item.field = numeric(entity, kinds)[0]?.name;
  }
  tidyScreen(item);
}

export function splitTabs(manifest, entity) {
  const known = partsFor(manifest, entity);
  const tab = (title, wanted) => ({ title, parts: wanted.filter((part) => known.includes(part)) });
  entity.tabs = [tab("Nội dung", ["fields", "lines", "links"]), tab("Trao đổi", ["comments"]), tab("Quá trình", ["steps", "history"])].filter(({ parts }) => parts.length > 0);
}

const eachText = { day: "ngày", week: "tuần", month: "tháng", quarter: "quý", year: "năm" };
const nameIn = (entity, name) => inner(columnOf(entity, name)?.title ?? "trường chưa chọn");
const sideText = (entity, side) => (side.each ? `${eachText[side.each]} của ${nameIn(entity, side.field)}` : nameIn(entity, side.field));

export function measureText(entity, { take = "count", field }) {
  return take === "count" ? "đếm số dòng" : `${inner(TAKES.find((item) => item.value === take).title)} ${nameIn(entity, field)}`;
}

function kindText(entity, view) {
  switch (view.kind ?? "list") {
    case "board":
      return `mỗi cột là một ${nameIn(entity, view.by.field)}`;
    case "calendar":
      return `xếp theo ${nameIn(entity, view.date)}${view.until ? ` tới ${nameIn(entity, view.until)}` : ""}`;
    case "gallery":
      return `ảnh ở ${nameIn(entity, view.image)}`;
    case "report":
      return `${measureText(entity, view)} theo ${sideText(entity, view.by)}${view.split ? ` và ${sideText(entity, view.split)}` : ""}`;
    default:
      return [view.by ? `gom theo ${sideText(entity, view.by)}` : null, view.edit ? "sửa ngay trong bảng" : null, `${(view.columns ?? firstColumns(entity)).length} cột`].filter(Boolean).join(", ");
  }
}

export function viewSentence(entity, view) {
  const limits = view.where?.length ? `, lọc theo ${view.where.length} điều kiện` : "";
  return `${kindTitle(view.kind)}: ${kindText(entity, view)}${limits}.`;
}
