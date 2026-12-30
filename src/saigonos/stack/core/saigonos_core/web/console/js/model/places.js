// SPDX-License-Identifier: Apache-2.0
import { mapNames } from "./formula.js";

const find = (manifest, name) => manifest.entities.find((entity) => entity.name === name);

function mapConditions(conditions, entity, change) {
  for (const condition of conditions ?? []) {
    for (const side of ["field", "other"].filter((key) => condition[key])) {
      condition[side] = change(entity, condition[side]);
    }
  }
}

function mapPaths(manifest, change) {
  for (const entity of manifest.entities) {
    for (const field of entity.fields) {
      if (field.formula) {
        field.formula = mapNames(field.formula, (path) => change(entity, path));
      }
      mapConditions(field.show_when, entity, change);
      const source = field.rollup && find(manifest, field.rollup.table);
      if (source) {
        for (const key of ["link", "field"].filter((name) => field.rollup[name])) {
          field.rollup[key] = change(source, field.rollup[key]);
        }
        mapConditions(field.rollup.where, source, change);
      }
    }
    for (const rule of entity.rules ?? []) {
      mapConditions(rule.when, entity, change);
      mapConditions(rule.check, entity, change);
      rule.fields &&= rule.fields.map((name) => change(entity, name));
      for (const key of ["start", "end"].filter((name) => rule[name])) {
        rule[key] = change(entity, rule[key]);
      }
    }
    if (entity.label) {
      entity.label = change(entity, entity.label);
    }
  }
}

export function renameField(manifest, target, field, fresh) {
  const old = field.name;
  if (old === fresh) {
    return;
  }
  mapPaths(manifest, (entity, path) => {
    const [first, inside] = path.split(".");
    const link = inside && entity.fields.find((item) => item.name === first);
    const head = entity === target && first === old ? fresh : first;
    const tail = link?.entity === target.name && inside === old ? fresh : inside;
    return tail ? `${head}.${tail}` : head;
  });
  field.name = fresh;
}

export function renameEntity(manifest, entity, fresh) {
  const old = entity.name;
  entity.name = fresh;
  for (const other of manifest.entities) {
    if (other.part_of === old) {
      other.part_of = fresh;
    }
    for (const field of other.fields) {
      if (field.entity === old) {
        field.entity = fresh;
      }
      if (field.rollup?.table === old) {
        field.rollup.table = fresh;
      }
    }
  }
}

export function sourcesOf(manifest, entity) {
  return manifest.entities.flatMap((source) => [
    ...(source.part_of === entity.name ? [{ table: source.name, title: source.title, source }] : []),
    ...source.fields
      .filter((field) => field.entity === entity.name)
      .map((field) => ({ table: source.name, link: field.name, title: `${source.title}, theo ${field.title}`, source })),
  ]);
}
