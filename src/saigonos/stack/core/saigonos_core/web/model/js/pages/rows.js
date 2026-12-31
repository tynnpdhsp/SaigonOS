// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button, link, outside } from "../../../shared/js/components/link.js";
import { inner } from "../../../shared/js/utils/names.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { boardScreen } from "../screens/board.js";
import { calendarScreen } from "../screens/calendar.js";
import { galleryScreen } from "../screens/gallery.js";
import { listScreen } from "../screens/list.js";
import { reportScreen } from "../screens/report.js";
import { settingsOf } from "../services/settings.js";
import { askedIn, pathFor } from "../utils/asked.js";
import { filtersOf, limitsOf } from "../utils/filters.js";
import { mayImport } from "../utils/sheetplan.js";

const SCREENS = { list: listScreen, board: boardScreen, calendar: calendarScreen, gallery: galleryScreen, report: reportScreen };

const FOUND = "Các dòng đã chọn";

function tabs(entity, screen) {
  const known = entity.screens.includes(screen);
  if (entity.screens.length < 2 && known) {
    return null;
  }
  const items = [...entity.screens, ...(known ? [] : [{ ...screen, title: FOUND }])].map((item) => {
    const node = link(pathFor(entity, { screen: item }), item.title, "tab");
    if (item.name === screen.name) {
      node.setAttribute("aria-current", "page");
    }
    return node;
  });
  const node = h("nav", { class: "tabs", "aria-label": `Các màn hình của ${inner(entity.title)}` }, items);
  requestAnimationFrame(() => node.querySelector("[aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" }));
  return node;
}

function adding(entity, go) {
  return [
    mayImport(entity) ? button("Nhập từ Excel", () => go(entity.path("nhap")), { kind: "secondary" }) : null,
    entity.can("create") ? button(`Thêm ${inner(entity.title)}`, () => go(entity.path("them")), { symbol: "plus" }) : null,
  ];
}

export async function rowsPage({ model, entity, query, signal, go }) {
  const asked = askedIn(entity, query);
  const { screen } = asked;
  const open = (changes) => go(pathFor(entity, { ...asked, page: 1, ...changes }));
  const kept = await settingsOf(entity, screen);
  const words = asked.search.split(/\s+/).filter(Boolean);
  const filters = filtersOf(entity, [...limitsOf(entity, screen.where), ...asked.limits]);
  const { tools, content } = await SCREENS[screen.kind]({ model, entity, screen, asked, kept, words, filters, open, signal, go });
  const more = [
    entity.can("delete") ? link(entity.path("da-xoa"), `Xem các ${inner(entity.title)} đã xóa`) : null,
    entity.public ? outside(`${BASE}gui/${entity.name}`, "Mở biểu mẫu công khai") : null,
  ].filter(Boolean);
  return { title: entity.title, tools: [...tools, ...adding(entity, go)], content: [tabs(entity, screen), ...content, more.length > 0 ? h("p", { class: "more-links" }, more) : null] };
}
