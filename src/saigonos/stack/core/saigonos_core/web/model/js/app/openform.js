// SPDX-License-Identifier: Apache-2.0
import { open } from "../../../shared/js/app/router.js";
import { resultPage, sendPage, sentPage, pathOf } from "../pages/public.js";
import { readFrom } from "../services/rows.js";
import { Model } from "../utils/model.js";

const VISITOR = "nguoi-gui";
const PATH = /^gui\/([a-z0-9_]+)(?:\/(da-gui|tra-cuu))?\/?$/;
const PAGES = { "da-gui": sentPage, "tra-cuu": resultPage };

export const tableIn = (path) => PATH.exec(path)?.[1] ?? null;

// Người gửi chỉ được thêm dòng, nên mô hình của trang chỉ gồm các trường của biểu mẫu
function modelOf(title, form) {
  const nothing = { label: "id", part_of: null, parts: [], linked: {}, rules: [], workflow: null, comments: false, tells: false, views: [], tabs: [], prints: [] };
  const access = [{ roles: [VISITOR], allow: ["create"], own: false, unit: false, person: null }];
  const entity = { ...nothing, name: form.name, source: form.name, title: form.title, fields: form.fields, access };
  return new Model({ title, entities: [entity] }, { sub: null, realm_access: { roles: [VISITOR] } });
}

export function openForm({ title, form, source, place }) {
  const model = modelOf(title, form);
  const entity = model.entity(form.name);
  const key = `${place}.${form.name}`;
  const context = {
    model,
    entity,
    form,
    source,
    keep: (code) => (code ? sessionStorage.setItem(key, code) : sessionStorage.removeItem(key)),
    kept: () => sessionStorage.getItem(key),
  };
  readFrom(source);
  return open({
    name: title,
    home: pathOf(form),
    menu() {},
    find(path) {
      const [, table, page] = PATH.exec(path) ?? [];
      const known = table === form.name && (page !== "tra-cuu" || form.results.length > 0);
      return known ? { page: (more) => (PAGES[page] ?? sendPage)({ ...context, ...more }) } : null;
    },
  });
}
