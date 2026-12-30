// SPDX-License-Identifier: Apache-2.0
import { limitText, readLimit } from "./filters.js";

const SORTS = 3;
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const OWN = { day: "ngay", span: "xem", from: "tu", to: "den" };

// Màn hình đang mở và những gì người dùng đã chọn, đọc từ đường dẫn
export function askedIn(entity, query) {
  const day = (name) => (DAY.test(query.get(name) ?? "") ? query.get(name) : null);
  return {
    screen: entity.screen(query.get("man") ?? ""),
    search: query.get("tim") ?? "",
    sort: (query.get("xep") ?? "").split(",").filter((item) => item && entity.shown(item.replace(/^-/, ""))).slice(0, SORTS),
    page: Math.max(1, Number.parseInt(query.get("trang") ?? "1", 10) || 1),
    limits: query.getAll("loc").map((text) => readLimit(entity, text)).filter(Boolean),
    day: day(OWN.day),
    from: day(OWN.from),
    to: day(OWN.to),
    span: query.get(OWN.span),
  };
}

export function queryFor(entity, { screen = null, search = "", sort = [], page = 1, limits = [], ...rest }) {
  const query = new URLSearchParams();
  if (screen?.name && screen !== entity.screens[0]) {
    query.set("man", screen.name);
  }
  if (search) {
    query.set("tim", search);
  }
  limits.forEach((limit) => query.append("loc", limitText(limit)));
  if (sort.length > 0) {
    query.set("xep", sort.join(","));
  }
  if (page > 1) {
    query.set("trang", String(page));
  }
  Object.entries(OWN).forEach(([key, name]) => rest[key] && query.set(name, rest[key]));
  return query;
}

export function pathFor(entity, asked) {
  const query = queryFor(entity, asked);
  return `${entity.path()}${query.size > 0 ? `?${query}` : ""}`;
}

export const filteredPath = (entity, limits) => pathFor(entity, { screen: entity.wholeList, limits });
