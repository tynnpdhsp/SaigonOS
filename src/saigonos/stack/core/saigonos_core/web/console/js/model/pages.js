// SPDX-License-Identifier: Apache-2.0
import { inner } from "../../../shared/js/utils/names.js";
import { isFlowing, tidyPages, tidyScreen } from "./follow.js";
import { columnOf, groupable, measureText } from "./screens.js";
import { MAKER, typeOf } from "./types.js";

export const BLOCK_LIMIT = 20;
export const MENU_LIMIT = 60;
export const FIRST_ROWS = 5;
export const BLOCK_KINDS = [
  { kind: "text", title: "Đoạn chữ", about: "Lời hướng dẫn hoặc thông báo cho mọi người" },
  { kind: "number", title: "Số liệu", about: "Một con số lớn, ví dụ số đơn chờ duyệt" },
  { kind: "chart", title: "Biểu đồ", about: "Cột, đường hoặc tròn, tính từ một bảng" },
  { kind: "list", title: "Danh sách ngắn", about: "Vài dòng cần chú ý, ví dụ việc sắp tới hạn" },
];
export const CHARTS = [
  { value: "bar", title: "Cột" },
  { value: "line", title: "Đường" },
  { value: "pie", title: "Tròn" },
];
export const PERIODS = [
  { value: "today", title: "Hôm nay" },
  { value: "this_week", title: "Tuần này" },
  { value: "this_month", title: "Tháng này" },
  { value: "this_quarter", title: "Quý này" },
  { value: "this_year", title: "Năm nay" },
];
export const APP_COLORS = [
  { value: "green", title: "Xanh lá" },
  { value: "teal", title: "Xanh ngọc" },
  { value: "blue", title: "Xanh dương" },
  { value: "brown", title: "Nâu" },
  { value: "red", title: "Đỏ" },
  { value: "gray", title: "Xám" },
];
export const MENU_ICONS = [
  ...[["table", "Bảng"], ["home", "Nhà"], ["inbox", "Hộp thư đến"], ["clock", "Đồng hồ"], ["calendar", "Lịch"], ["file", "Văn bản"], ["folder", "Thư mục"], ["mail", "Thư"], ["users", "Người"], ["building", "Tòa nhà"]],
  ...[["box", "Hộp"], ["cart", "Giỏ hàng"], ["tool", "Cờ lê"], ["money", "Tiền"], ["chart", "Biểu đồ"], ["check", "Dấu kiểm"], ["flag", "Cờ"], ["car", "Xe"], ["book", "Sách"]],
].map(([value, title]) => ({ value, title }));

const PAGES = { home: { title: "Trang chủ", icon: "home" }, waiting: { title: "Chờ tôi xử lý", icon: "inbox" }, watch: { title: "Theo dõi xử lý", icon: "clock" } };
const DATA = ["view", "where", "take", "field", "by", "split", "date"];

const find = (manifest, name) => manifest.entities.find((entity) => entity.name === name);
export const openTables = (manifest) => manifest.entities.filter((entity) => !entity.part_of && entity.title);

const firstSide = (entity, kinds) => groupable(entity, kinds).find((field) => typeOf(field) === "choice") ?? MAKER;

function firstData(entity, kind, kinds) {
  if (kind === "chart") {
    return { by: { field: firstSide(entity, kinds).name } };
  }
  const list = kind === "list" && entity.views?.find((view) => !view.kind);
  return list ? { view: list.name } : {};
}

export function addBlock(manifest, kind, kinds = {}) {
  const [entity] = openTables(manifest);
  const block = kind === "text" ? { kind, text: "" } : { kind, title: "", table: entity.name, ...firstData(entity, kind, kinds) };
  if (!manifest.home && manifest.menu && !manifest.menu.some((item) => item.show === "home")) {
    manifest.menu.unshift({ show: "home" });
  }
  manifest.home = [...(manifest.home ?? []), block];
  return block;
}

export function dropBlock(manifest, block) {
  manifest.home = manifest.home.filter((item) => item !== block);
  tidyPages(manifest);
}

export function turnBlock(manifest, block, table, kinds = {}) {
  DATA.forEach((key) => delete block[key]);
  block.table = table;
  Object.assign(block, firstData(find(manifest, table), block.kind, kinds));
}

export function tidyBlock(block) {
  tidyScreen(block);
  if (block.rows === FIRST_ROWS) {
    delete block.rows;
  }
  if (block.chart === "bar") {
    delete block.chart;
  }
  if (!block.period) {
    delete block.date;
  }
}

export function blockSentence(manifest, block) {
  const kind = BLOCK_KINDS.find((item) => item.kind === block.kind).title;
  if (block.kind === "text") {
    return kind;
  }
  const entity = find(manifest, block.table);
  if (!entity) {
    return `${kind}: chưa chọn bảng.`;
  }
  const limits = block.where?.length ? `, lọc theo ${block.where.length} điều kiện` : "";
  if (block.kind === "list") {
    const view = entity.views?.find((item) => item.name === block.view);
    return `${kind}: ${view ? `màn hình ${view.title} của bảng ${entity.title}` : `bảng ${entity.title}`}${limits}.`;
  }
  const side = block.kind === "chart" && block.by ? ` theo ${inner(columnOf(entity, block.by.field)?.title ?? "trường chưa chọn")}` : "";
  return `${kind}: ${measureText(entity, block)} của bảng ${entity.title}${side}${limits}.`;
}

export const defaultMenu = (manifest) => [
  ...(manifest.home ? [{ show: "home" }] : []),
  ...(isFlowing(manifest) ? [{ show: "waiting" }] : []),
  ...openTables(manifest).map((entity) => ({ table: entity.name })),
  ...(isFlowing(manifest) ? [{ show: "watch" }] : []),
];

const keyOf = ({ show, table, view }) => (show ? `show:${show}` : `${table}:${view ?? ""}`);

export function placeFrom(key) {
  if (key.startsWith("show:")) {
    return { show: key.slice(5) };
  }
  const [table, view] = key.split(":");
  return { table, ...(view ? { view } : {}) };
}

// Tên và biểu tượng mà menu dùng khi mục không đặt riêng
export function shownItem(manifest, item) {
  if (item.show) {
    return PAGES[item.show];
  }
  const entity = find(manifest, item.table);
  const view = entity?.views?.find((other) => other.name === item.view);
  return { title: view?.title ?? entity?.title ?? "Bảng đã bỏ", icon: "table", from: view ? entity.title : null };
}

export function menuChoices(manifest) {
  const used = new Set((manifest.menu ?? []).map(keyOf));
  const places = [...defaultMenu(manifest).map(keyOf), ...openTables(manifest).flatMap((entity) => (entity.views ?? []).map((view) => `${entity.name}:${view.name}`))];
  return places
    .filter((key) => !used.has(key))
    .map((key) => {
      const { title, from } = shownItem(manifest, placeFrom(key));
      return { value: key, title: from ? `${from}, màn hình ${title}` : title };
    });
}

export function tidyItem(item) {
  for (const key of ["title", "icon", "group"].filter((name) => !item[name])) {
    delete item[key];
  }
}
