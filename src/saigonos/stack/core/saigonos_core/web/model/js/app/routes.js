// SPDX-License-Identifier: Apache-2.0
import { delegationsPage } from "../pages/delegations.js";
import { editPage, newPage } from "../pages/form.js";
import { importPage } from "../pages/import.js";
import { rowPage } from "../pages/row.js";
import { rowsPage } from "../pages/rows.js";
import { waitingPage } from "../pages/waiting.js";
import { watchPage } from "../pages/watch.js";

const PATH = /^du-lieu\/([a-z0-9_]+)(?:\/(?:(them)|(nhap)|([0-9]+)(?:\/(sua))?))?$/;

export const WAITING = "cho-xu-ly";
const PAGES = {
  [WAITING]: { page: waitingPage, menu: WAITING },
  "uy-quyen": { page: delegationsPage, menu: WAITING },
  "theo-doi": { page: watchPage, menu: "theo-doi" },
};

export function routesOf(model) {
  const flowing = model.flows().length > 0;
  const watching = model.watched().length > 0;
  const tables = model.entities
    .filter((entity) => !entity.whole && (entity.can("read") || entity.can("create")))
    .map((entity) => ({ path: entity.path(), label: entity.title, icon: "table" }));
  const items = [
    ...(flowing ? [{ path: WAITING, label: "Chờ tôi xử lý", icon: "inbox" }] : []),
    ...tables,
    ...(watching ? [{ path: "theo-doi", label: "Theo dõi xử lý", icon: "clock" }] : []),
  ];

  function find(path) {
    const own = Object.hasOwn(PAGES, path) && (path === "theo-doi" ? watching : flowing) ? PAGES[path] : null;
    if (own) {
      return { page: (context) => own.page({ ...context, model }), menu: own.menu };
    }
    const [, name, creating, importing, id, editing] = PATH.exec(path) ?? [];
    const entity = model.entity(name);
    if (!entity || entity.whole) {
      return null;
    }
    let page = creating || !entity.can("read") ? newPage : rowsPage;
    if (importing) {
      page = importPage;
    }
    if (id) {
      page = editing ? editPage : rowPage;
    }
    return { page: (context) => page({ ...context, model, entity, id }), menu: entity.path() };
  }

  return { items, find, home: tables[0]?.path };
}
