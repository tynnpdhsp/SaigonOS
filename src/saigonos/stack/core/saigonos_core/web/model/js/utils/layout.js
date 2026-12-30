// SPDX-License-Identifier: Apache-2.0
const FIRST_GROUP = "Thông tin";

function restsOn(entity, field, part) {
  if (field.type === "rollup") {
    return field.rollup.table === part;
  }
  return field.type === "formula" && field.names.some((name) => !name.includes(".") && restsOn(entity, entity.field(name), part));
}

export function layoutOf(entity) {
  const parts = entity.lines.map((part) => ({ part, totals: entity.fields.filter((field) => restsOn(entity, field, part.name)) }));
  const placed = new Set(parts.flatMap(({ totals }) => totals));
  const groups = [{ title: FIRST_GROUP, fields: [] }];
  for (const field of entity.fields) {
    if (field.group) {
      groups.push({ title: field.group, fields: [] });
    }
    if (!placed.has(field)) {
      groups.at(-1).fields.push(field);
    }
  }
  return { groups: groups.filter(({ fields }) => fields.length > 0), parts };
}
