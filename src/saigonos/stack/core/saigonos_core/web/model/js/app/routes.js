// SPDX-License-Identifier: Apache-2.0
import { deletedPage } from "../pages/deleted.js";
import { delegationsPage } from "../pages/delegations.js";
import { editPage, newPage } from "../pages/form.js";
import { blocksFor, homePage } from "../pages/home.js";
import { importPage } from "../pages/import.js";
import { printPage } from "../pages/print.js";
import { rowPage } from "../pages/row.js";
import { rowsPage } from "../pages/rows.js";
import { waitingPage } from "../pages/waiting.js";
import { watchPage } from "../pages/watch.js";
import { pathFor } from "../utils/asked.js";

const PATH = /^du-lieu\/([a-z0-9_]+)(?:\/(?:(them)|(nhap)|(da-xoa)|([0-9]+)(?:\/(?:(sua)|in\/([a-z0-9_]+)))?))?$/;
const HOME = "trang-chu";
const WATCH = "theo-doi";

export const WAITING = "cho-xu-ly";
const PAGES = {
  [HOME]: { page: homePage, menu: HOME, show: "home" },
  [WAITING]: { page: waitingPage, menu: WAITING, show: "waiting" },
  "uy-quyen": { page: delegationsPage, menu: WAITING, show: "waiting" },
  [WATCH]: { page: watchPage, menu: WATCH, show: "watch" },
};
const MADE = {
  home: { path: HOME, label: "Trang chủ", icon: "home" },
  waiting: { path: WAITING, label: "Chờ tôi xử lý", icon: "inbox" },
  watch: { path: WATCH, label: "Theo dõi xử lý", icon: "clock" },
};

function itemFor(model, ready, { show, table, view, title, icon }) {
  if (show) {
    return ready[show] ? { ...MADE[show], label: title ?? MADE[show].label, icon: icon ?? MADE[show].icon } : null;
  }
  const entity = model.entity(table);
  const screen = view ? entity.screens.find((item) => item.name === view) : null;
  if (!(entity.can("read") || entity.can("create")) || (view && !screen)) {
    return null;
  }
  return { path: screen ? pathFor(entity, { screen }) : entity.path(), label: title ?? screen?.title ?? entity.title, icon: icon ?? "table", table };
}

// Tên nhóm đứng trước mục đầu tiên của nhóm mà người này thấy
function menuOf(model, ready) {
  const asked = model.menu.length > 0 ? model.menu : [{ show: "home" }, { show: "waiting" }, ...model.entities.filter((entity) => !entity.whole).map((entity) => ({ table: entity.name })), { show: "watch" }];
  const items = [];
  let group = null;
  for (const wanted of asked) {
    group = wanted.group ?? group;
    const item = itemFor(model, ready, wanted);
    if (item) {
      items.push({ ...item, group });
      group = null;
    }
  }
  return items;
}

export function routesOf(model) {
  const ready = { home: blocksFor(model).length > 0, waiting: model.flows().length > 0, watch: model.watched().length > 0 };
  const items = menuOf(model, ready);

  function menuFor(entity) {
    const screen = entity.screen(new URLSearchParams(location.search).get("man") ?? "");
    const path = pathFor(entity, { screen });
    return (items.find((item) => item.path === path) ?? items.find((item) => item.table === entity.name))?.path;
  }

  function find(path) {
    const own = Object.hasOwn(PAGES, path) && ready[PAGES[path].show] ? PAGES[path] : null;
    if (own) {
      return { page: (context) => own.page({ ...context, model }), menu: own.menu };
    }
    const [, name, creating, importing, deleted, id, editing, print] = PATH.exec(path) ?? [];
    const entity = model.entity(name);
    if (!entity || entity.whole) {
      return null;
    }
    let page = creating || !entity.can("read") ? newPage : rowsPage;
    if (importing || deleted) {
      page = importing ? importPage : deletedPage;
    }
    if (id) {
      page = editing ? editPage : print ? printPage : rowPage;
    }
    return { page: (context) => page({ ...context, model, entity, id, print }), menu: menuFor(entity) };
  }

  return { items, find, home: ready.home ? HOME : items.find((item) => item.table)?.path };
}
