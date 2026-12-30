// SPDX-License-Identifier: Apache-2.0
import { editPage, newPage } from "../pages/form.js";
import { importPage } from "../pages/import.js";
import { rowPage } from "../pages/row.js";
import { rowsPage } from "../pages/rows.js";

const PATH = /^du-lieu\/([a-z0-9_]+)(?:\/(?:(them)|(nhap)|([0-9]+)(?:\/(sua))?))?$/;

export function routesOf(model) {
  const items = model.entities
    .filter((entity) => !entity.whole && (entity.can("read") || entity.can("create")))
    .map((entity) => ({ path: entity.path(), label: entity.title, icon: "table" }));

  function find(path) {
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

  return { items, find };
}
