// SPDX-License-Identifier: Apache-2.0

export const sees = ({ viewers = [] }, roles) => viewers.length === 0 || viewers.some((role) => roles.has(role));

// Tên của một nhóm trên form đi theo trường đầu tiên còn lại của nhóm
export function keptFields(fields, test) {
  const found = [];
  let group = null;
  for (const field of fields) {
    group = field.group ?? group;
    if (test(field)) {
      found.push(group ? { ...field, group } : field);
      group = null;
    }
  }
  return found;
}

// Bản mô tả ứng dụng cho một người: bỏ các trường người đó không được xem, cùng các màn hình, khối trang chủ
// và mẫu in cần tới những trường này
export function sighted(data, roles) {
  if (data.entities.every(({ fields }) => fields.every((field) => sees(field, roles)))) {
    return data;
  }
  const tables = new Map(data.entities.map((entity) => [entity.name, entity]));

  function blind(entity, path) {
    const [name, inside] = path.split(".");
    const field = entity.fields.find((item) => item.name === name);
    return Boolean(field) && (!sees(field, roles) || (Boolean(inside) && blind(tables.get(field.entity), inside)));
  }

  const usable = (entity, { where, by, split, field, date, until, image }) =>
    ![...where.map((item) => item.field), by?.field, split?.field, field, date, until, image].some((name) => name && blind(entity, name));

  function viewFor(entity, view) {
    const clear = (names) => names.filter((name) => !blind(entity, name));
    const { label, ...rest } = view;
    return { ...rest, ...(label && !blind(entity, label) ? { label } : {}), columns: clear(view.columns), totals: clear(view.totals), sort: view.sort.filter(({ field }) => !blind(entity, field)) };
  }

  function entityFor(entity) {
    const asked = ({ field, other }) => ![field, other].some((name) => name && blind(entity, name));
    const actions = entity.workflow?.actions.map((action) => ({ ...action, when: action.when.filter(asked) }));
    const linked = Object.entries(entity.linked).map(([link, names]) => [link, names.filter((name) => !blind(entity, `${link}.${name}`))]);
    return {
      ...entity,
      fields: keptFields(entity.fields, (field) => sees(field, roles)),
      all: entity.fields,
      linked: Object.fromEntries(linked),
      workflow: entity.workflow && { ...entity.workflow, actions },
      views: entity.views.filter((view) => usable(entity, view)).map((view) => viewFor(entity, view)),
      prints: entity.prints.filter(({ names, blocks }) => !names.some((name) => blind(entity, name)) && !blocks.some(({ table, columns }) => columns.some((name) => blind(tables.get(table), name)))),
    };
  }

  function shows({ table, view, ...block }) {
    const entity = tables.get(table);
    const screen = entity?.views.find((item) => item.name === view);
    return !entity || (usable(entity, block) && (!screen || usable(entity, screen)));
  }

  return { ...data, home: (data.home ?? []).filter(shows), entities: data.entities.map(entityFor) };
}
