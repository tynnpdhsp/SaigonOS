// SPDX-License-Identifier: Apache-2.0
import { mapConditions, mapScreens, renameTable, screenConditions } from "./follow.js";
import { mapNames } from "./formula.js";
import { mapTexts } from "./services.js";
import { kindOf, MAKER, typeOf } from "./types.js";
import { mapPlaces } from "./words.js";

const find = (manifest, name) => manifest.entities.find((entity) => entity.name === name);

function mapAutomation(manifest, entity, item, change) {
  item.on.fields &&= item.on.fields.map((name) => change(entity, name));
  if (item.on.field) {
    item.on.field = change(entity, item.on.field);
  }
  mapConditions(item.when, entity, change);
  for (const doing of item.do) {
    const linked = doing.link && entity.fields.find((field) => field.name === doing.link);
    const target = doing.kind === "add" ? find(manifest, doing.table) : linked ? find(manifest, linked.entity) : entity;
    for (const given of doing.values ?? []) {
      given.field = target ? change(target, given.field) : given.field;
      if (given.copy) {
        given.copy = change(entity, given.copy);
      }
      if (given.formula) {
        given.formula = mapNames(given.formula, (path) => change(entity, path));
      }
    }
    if (doing.link) {
      doing.link = change(entity, doing.link);
    }
    for (const to of doing.to ?? []) {
      for (const key of ["person", "email"].filter((name) => to[name])) {
        to[key] = change(entity, to[key]);
      }
    }
    for (const part of ["title", "body", "path"].filter((name) => doing[name])) {
      doing[part] = mapPlaces(doing[part], (path) => change(entity, path));
    }
    if (doing.json) {
      doing.json = mapTexts(doing.json, (text) => mapPlaces(text, (path) => change(entity, path)));
    }
    for (const result of doing.results ?? []) {
      result.field = change(entity, result.field);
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
        for (const pair of field.rollup.match ?? []) {
          Object.assign(pair, { field: change(entity, pair.field), to: change(source, pair.to) });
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
    for (const rule of entity.access.filter((item) => item.person)) {
      rule.person = change(entity, rule.person);
    }
    for (const action of entity.workflow?.actions ?? []) {
      mapConditions(action.when, entity, change);
      action.fields &&= action.fields.map((name) => change(entity, name));
      action.optional &&= action.optional.map((name) => change(entity, name));
      action.by.filter((doer) => doer.person).forEach((doer) => (doer.person = change(entity, doer.person)));
    }
    for (const item of entity.automations ?? []) {
      mapAutomation(manifest, entity, item, change);
    }
    for (const { deadline } of (entity.workflow?.states ?? []).filter((state) => state.deadline?.field)) {
      deadline.field = change(entity, deadline.field);
    }
    if (entity.label) {
      entity.label = change(entity, entity.label);
    }
  }
  mapScreens(manifest, change);
}

function conditionsOf(manifest) {
  const own = manifest.entities.flatMap((entity) => [
    ...entity.fields.flatMap((field) => [
      { entity, conditions: field.show_when },
      { entity: field.rollup && find(manifest, field.rollup.table), conditions: field.rollup?.where },
    ]),
    ...(entity.rules ?? []).flatMap((rule) => [{ entity, conditions: rule.when }, { entity, conditions: rule.check }]),
    ...(entity.workflow?.actions ?? []).map((action) => ({ entity, conditions: action.when })),
    ...(entity.automations ?? []).map((item) => ({ entity, conditions: item.when })),
  ]);
  return [...own, ...screenConditions(manifest)];
}

// Giá trị của một lựa chọn hoặc trạng thái đổi thì mọi điều kiện so sánh với nó đi theo
export function mapValues(manifest, target, name, old, fresh) {
  for (const { entity, conditions } of conditionsOf(manifest).filter((item) => item.entity && item.conditions)) {
    const paths = new Set([...(entity === target ? [name] : []), ...entity.fields.filter((field) => field.entity === target.name).map((field) => `${field.name}.${name}`)]);
    for (const condition of conditions.filter(({ field }) => paths.has(field))) {
      if (Array.isArray(condition.value)) {
        condition.value = condition.value.map((value) => (value === old ? fresh : value));
      } else if (condition.value === old) {
        condition.value = fresh;
      }
    }
  }
}

export function mapStates(manifest, target, old, fresh) {
  if (old === fresh) {
    return;
  }
  mapValues(manifest, target, "state", old, fresh);
  for (const action of target.workflow.actions) {
    action.from = action.from.map((name) => (name === old ? fresh : name));
    action.to = action.to === old ? fresh : action.to;
  }
  for (const item of target.automations ?? []) {
    item.on.states &&= item.on.states.map((name) => (name === old ? fresh : name));
  }
  if (target.workflow.existing === old) {
    target.workflow.existing = fresh;
  }
  target.fields.filter((field) => field.at === old).forEach((field) => (field.at = fresh));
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
  const columns = target.rows_from?.columns ?? {};
  if (old in columns) {
    columns[fresh] = columns[old];
    delete columns[old];
  }
}

export function renameEntity(manifest, entity, fresh) {
  const old = entity.name;
  entity.name = fresh;
  renameTable(manifest, old, fresh);
  for (const other of manifest.entities) {
    if (other.part_of === old) {
      other.part_of = fresh;
    }
    for (const doing of (other.automations ?? []).flatMap((item) => item.do).filter((item) => item.table === old)) {
      doing.table = fresh;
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

const PAIRED = new Set(["text", "integer", "boolean", "date", "choice", "reference", "person"]);
const fieldsIn = (entity) => [...entity.fields.filter((field) => field.title), MAKER];

const titled = (field) => field.title.trim().toLowerCase();

export function sourcesOf(manifest, entity, kinds = {}) {
  const linked = manifest.entities.flatMap((source) => [
    ...(source.part_of === entity.name ? [{ table: source.name, title: source.title, source }] : []),
    ...source.fields
      .filter((field) => field.entity === entity.name)
      .map((field) => ({ table: source.name, link: field.name, title: `${source.title}, theo ${field.title}`, source })),
  ]);
  const others = manifest.entities
    .filter((source) => source !== entity && source.title && pairsOf(entity, source, kinds).length > 0)
    .map((source) => ({ table: source.name, matched: true, title: `${source.title}, theo giá trị giống nhau`, source }));
  return [...linked, ...others];
}

export function pairsOf(entity, source, kinds) {
  const alike = (field) => (other) =>
    !other.many && (PAIRED.has(typeOf(other)) || typeOf(other) === "formula") && kindOf(source, other, kinds) === kindOf(entity, field, kinds) && other.entity === field.entity;
  return fieldsIn(entity)
    .filter((field) => PAIRED.has(typeOf(field)) && !field.many)
    .map((field) => ({ field, matches: fieldsIn(source).filter(alike(field)) }))
    .filter(({ matches }) => matches.length > 0);
}

export function firstPair(entity, source, kinds, used = []) {
  const free = pairsOf(entity, source, kinds).filter(({ field }) => !used.some((pair) => pair.field === field.name));
  const alike = ({ field, matches }) => field !== MAKER && matches.find((other) => titled(other) === titled(field));
  const found = free.find(alike) ?? free.find(({ field }) => field.type === "person") ?? free[0];
  return found ? { field: found.field.name, to: (alike(found) || found.matches[0]).name } : null;
}
