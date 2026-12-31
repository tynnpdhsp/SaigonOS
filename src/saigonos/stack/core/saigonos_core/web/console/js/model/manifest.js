// SPDX-License-Identifier: Apache-2.0
import { freeName, slug } from "../../../shared/js/utils/names.js";
import { forgetField } from "./automations.js";
import { tidyAction } from "./flows.js";
import { forgetColumn, mapRoles, tidyPages } from "./follow.js";
import { choicesIn } from "./guess.js";
import { firstPair, mapValues, renameEntity, renameField, sourcesOf } from "./places.js";
import { keptOptions, NAMING, takes, typeOf } from "./types.js";

export const ENTITY_LIMIT = 40;
export const FIELD_LIMIT = 60;
const RIGHTS = ["read", "create", "update", "delete"];
const SEEING = ["read", "update", "delete"];
const ENTITY = { length: 28, fallback: "bang" };
const FIELD = { length: 26, fallback: "truong" };
const CHOICE = { length: 26, fallback: "lua_chon" };
const ROLE = { length: 31, fallback: "vai-tro", mark: "-" };
const RULE = { length: 26, fallback: "quy_tac" };
const USED_BY_CORE = [
  ...["id", "owner", "owner_name", "owner_unit", "created_at", "updated_at", "search_text", "parent", "position"],
  ...["select", "order", "limit", "offset", "columns", "on_conflict", "and", "or", "not"],
];

const ALL = ["all"];
const OWN = ["own"];
const TOGETHER = ["own", "unit"];
export const LEVELS = [
  { level: "none", title: "Không được xem", rights: {} },
  { level: "read", title: "Chỉ xem", rights: { read: ALL } },
  { level: "own", title: "Dòng của mình", rights: { read: OWN, create: ALL, update: OWN, delete: OWN } },
  { level: "unit", title: "Dòng của đơn vị mình", rights: { read: TOGETHER, create: ALL, update: TOGETHER, delete: TOGETHER } },
  { level: "read-own", title: "Xem hết, sửa dòng của mình", rights: { read: ALL, create: ALL, update: OWN, delete: OWN } },
  { level: "all", title: "Toàn quyền", rights: { read: ALL, create: ALL, update: ALL, delete: ALL } },
];
export const YEAR = /^năm(?!\p{L})/iu;

export function complete(manifest) {
  manifest.entities?.forEach((entity) => (entity.access ??= []));
  return manifest;
}

export class Published {
  constructor(published) {
    this.version = published?.version ?? null;
    this.manifest = published?.manifest ? complete(published.manifest) : null;
    this.hidden = published?.hidden ?? { entities: [], fields: {} };
  }

  get entities() {
    return this.manifest?.entities ?? [];
  }

  entity(name) {
    return this.entities.find((entity) => entity.name === name);
  }

  field(entity, name) {
    return this.entity(entity)?.fields.find((field) => field.name === name);
  }

  role(name) {
    return this.manifest?.roles.some((role) => role.name === name) ?? false;
  }

  droppedFields(entity) {
    const kept = new Set(entity.fields.map((field) => field.name));
    const now = (this.entity(entity.name)?.fields ?? []).filter((field) => !kept.has(field.name));
    const before = (this.hidden.fields[entity.name] ?? []).filter((field) => !kept.has(field.name));
    return [...now, ...before];
  }

  droppedEntities(manifest) {
    const kept = new Set(manifest.entities.map((entity) => entity.name));
    return [...this.entities, ...this.hidden.entities].filter((entity) => !kept.has(entity.name));
  }
}

export function entityName(manifest, published, title, except = null) {
  const taken = manifest.entities.filter((entity) => entity !== except).map((entity) => entity.name);
  return freeName(title, { ...ENTITY, taken: [...taken, ...published.droppedEntities(manifest).map((entity) => entity.name)] });
}

export function fieldName(entity, published, title, except = null) {
  const taken = entity.fields.filter((field) => field !== except).map((field) => field.name);
  const own = except?.entity === entity.name ? [entity.name] : [];
  return freeName(title, { ...FIELD, taken: [...USED_BY_CORE, ...own, ...taken, ...published.droppedFields(entity).map((field) => field.name)] });
}

function firstAccess(manifest) {
  const roles = manifest.roles.map((role) => role.name);
  const access = roles.length > 0 ? [{ roles: roles.slice(0, 1), allow: [...RIGHTS] }] : [];
  if (roles.length > 1) {
    access.push({ roles: roles.slice(1), allow: ["read"] });
  }
  return access;
}

export function addEntity(manifest, published, title) {
  const entity = { name: entityName(manifest, published, title), title, fields: [{ name: "ten", title: "Tên", required: true }], access: firstAccess(manifest) };
  manifest.entities.push(entity);
  return entity;
}

export function tableFromSheet(manifest, published, { title, file, sheet, count, columns }) {
  const entity = addEntity(manifest, published, title);
  entity.fields = [];
  const places = {};
  for (const { at, title: name, type, cells, format, unique, max_length, naming, required } of columns) {
    const field = addField(manifest, entity, published, type);
    if (type === "choice") {
      choicesIn(cells).forEach((text) => addChoice(field, text));
    }
    Object.assign(field, { required, default: undefined, format, unique, max_length });
    retitleField(manifest, entity, published, field, name.trim());
    tidy(field);
    places[field.name] = at;
    if (naming && entity.fields.some((other) => other !== field && NAMING.has(typeOf(other)))) {
      entity.label = field.name;
    }
  }
  entity.rows_from = { sheet, file, count, columns: places };
  return entity;
}

export const mayHold = (manifest, entity) =>
  manifest.entities.some((item) => item.part_of === entity.name) ? [] : manifest.entities.filter((item) => item !== entity && !item.part_of);

export function putInside(manifest, entity, parent) {
  if (parent) {
    entity.part_of = parent;
    entity.access = [];
    delete entity.workflow;
    delete entity.comments;
    delete entity.automations;
    delete entity.rows_from;
    ["views", "tabs", "prints", "public"].forEach((key) => delete entity[key]);
  } else {
    delete entity.part_of;
    entity.access = firstAccess(manifest);
  }
  tidyPages(manifest);
}

export function retitleEntity(manifest, published, entity, title) {
  entity.title = title;
  if (!published.entity(entity.name)) {
    renameEntity(manifest, entity, entityName(manifest, published, title, entity));
  }
}

export function dropEntity(manifest, entity) {
  const gone = new Set([entity.name, ...partsOf(manifest, entity).map((part) => part.name)]);
  manifest.entities = manifest.entities.filter((item) => !gone.has(item.name));
  for (const other of manifest.entities) {
    for (const field of other.fields.filter((item) => gone.has(item.entity) || gone.has(item.rollup?.table))) {
      other.fields = other.fields.filter((item) => item !== field);
      forgetColumn(manifest, other, field.name);
    }
  }
  tidyPages(manifest);
}

export const partsOf = (manifest, entity) => manifest.entities.filter((item) => item.part_of === entity.name);
export const linksTo = (manifest, entity) =>
  manifest.entities.filter((other) => other !== entity && other.fields.some((field) => field.entity === entity.name));

function firstOptions(manifest, entity, type) {
  if (type === "choice" || type === "multi_choice") {
    return { choices: [] };
  }
  if (type === "boolean") {
    return { required: true, default: false };
  }
  if (type === "reference") {
    const target = manifest.entities.find((item) => item !== entity && !item.part_of) ?? entity;
    return { entity: target.name, title: target === entity ? "" : target.title };
  }
  if (type === "code") {
    return { title: "Số", pattern: `${initials(entity.title)}-{year}-{number:4}` };
  }
  if (type === "rollup") {
    const [source] = sourcesOf(manifest, entity);
    return { rollup: source ? sourceIn(entity, source) : { table: "", take: "count" } };
  }
  return type === "formula" ? { formula: "" } : {};
}

export const sourceIn = (entity, { table, link, matched, source }, kinds = {}) => ({
  table,
  ...(link ? { link } : {}),
  ...(matched ? { match: [firstPair(entity, source, kinds)] } : {}),
  take: "count",
});

const initials = (title) => slug(title).split("_").filter(Boolean).map((word) => word[0]).join("").slice(0, 3).toUpperCase() || "M";

export function addField(manifest, entity, published, type) {
  const field = { name: "", title: "", ...(type === "text" ? {} : { type }), ...firstOptions(manifest, entity, type) };
  field.name = fieldName(entity, published, field.title, field);
  entity.fields.push(field);
  return field;
}

export function retitleField(manifest, entity, published, field, title) {
  if (takes(typeOf(field), "plain") && YEAR.test(title) && !YEAR.test(field.title)) {
    field.plain = true;
  }
  field.title = title;
  if (!published.field(entity.name, field.name)) {
    renameField(manifest, entity, field, fieldName(entity, published, title, field));
  }
}

export function dropField(manifest, entity, field) {
  entity.fields = entity.fields.filter((item) => item !== field);
  forget(entity, field.name);
  forgetField(manifest, entity, field.name);
  forgetColumn(manifest, entity, field.name);
  tidyPages(manifest);
}

function forget(entity, name) {
  delete entity.rows_from?.columns[name];
  for (const action of entity.workflow?.actions ?? []) {
    action.fields &&= action.fields.filter((item) => item !== name);
    action.optional &&= action.optional.filter((item) => item !== name);
    action.by = action.by.filter((doer) => doer.person !== name);
    tidyAction(action);
  }
  for (const state of (entity.workflow?.states ?? []).filter((item) => item.deadline?.field === name)) {
    delete state.deadline;
  }
  entity.access = entity.access.filter((rule) => rule.person !== name);
  if (entity.label === name) {
    delete entity.label;
  }
}

export function retypeField(manifest, entity, field, type) {
  const kept = Object.fromEntries(["hint", "group", "wide", ...keptOptions(field, type)].filter((option) => option in field).map((option) => [option, field[option]]));
  const { name, title } = field;
  const first = firstOptions(manifest, entity, type);
  for (const key of Object.keys(field)) {
    delete field[key];
  }
  Object.assign(field, { name, title: title || first.title || "", ...(type === "text" ? {} : { type }) }, { ...first, title: title || first.title || "" }, kept);
  if (type !== "person") {
    entity.access = entity.access.filter((rule) => rule.person !== name);
  }
  if (entity.label === name && !NAMING.has(type)) {
    delete entity.label;
  }
  tidy(field);
}

const LIMITS = ["editors", "viewers"];
const LISTS = new Set(["show_when", ...LIMITS]);

export function tidy(field) {
  for (const [key, value] of Object.entries(field)) {
    if (value === undefined || value === null || value === false || value === "" || (LISTS.has(key) && value.length === 0)) {
      if (key !== "title" && key !== "formula" && !(key === "default" && value === false)) {
        delete field[key];
      }
    }
  }
}

const usedValues = (field, live) => [...(live?.choices ?? []), ...field.choices].flatMap((choice) => [choice.value, ...(choice.replaces ?? [])]);

export function addChoice(field, title, live = null) {
  const choice = { value: freeName(title, { ...CHOICE, taken: usedValues(field, live) }), title };
  field.choices.push(choice);
  return choice;
}

export function retitleChoice(field, choice, title, live = null, place = null) {
  choice.title = title;
  if (live?.choices?.some((item) => item.value === choice.value)) {
    return;
  }
  const old = choice.value;
  const taken = usedValues(field, live).filter((value) => value !== old);
  choice.value = freeName(title, { ...CHOICE, taken });
  if (field.default === old) {
    field.default = choice.value;
  }
  if (place) {
    mapValues(place.manifest, place.entity, field.name, old, choice.value);
  }
}

export function dropChoice(field, choice) {
  field.choices = field.choices.filter((item) => item !== choice);
  if (field.default === choice.value) {
    delete field.default;
  }
}

export function droppedChoices(field, live) {
  const kept = new Set(field.choices.map((choice) => choice.value));
  return (live?.choices ?? [])
    .filter((choice) => !kept.has(choice.value))
    .map((choice) => ({ ...choice, moved: field.choices.find((item) => item.replaces?.includes(choice.value))?.value ?? "" }));
}

export function replaceChoice(field, value, fresh) {
  for (const choice of field.choices) {
    const replaces = (choice.replaces ?? []).filter((item) => item !== value);
    if (choice.value === fresh) {
      replaces.push(value);
    }
    if (replaces.length > 0) {
      choice.replaces = replaces;
    } else {
      delete choice.replaces;
    }
  }
}

export function restoreChoice(field, choice) {
  const { value, title, color } = choice;
  replaceChoice(field, value, null);
  field.choices.push({ value, title, ...(color ? { color } : {}) });
}

const RULE_PARTS = {
  check: { check: [{ field: "", op: "filled" }] },
  unique: { fields: [] },
  no_overlap: { fields: [], start: "", end: "" },
};

export function addRule(entity, kind) {
  const taken = (entity.rules ?? []).map((rule) => rule.name);
  const rule = { name: freeName("", { ...RULE, taken }), kind, message: "", ...structuredClone(RULE_PARTS[kind]) };
  entity.rules = [...(entity.rules ?? []), rule];
  return rule;
}

export function sayRule(entity, published, rule, message) {
  rule.message = message;
  if (!published.entity(entity.name)?.rules?.some((item) => item.name === rule.name)) {
    const taken = entity.rules.filter((item) => item !== rule).map((item) => item.name);
    rule.name = freeName(message, { ...RULE, taken });
  }
}

export function dropRule(entity, rule) {
  entity.rules = entity.rules.filter((item) => item !== rule);
  if (entity.rules.length === 0) {
    delete entity.rules;
  }
}

export function moved(list, from, to) {
  const [item] = list.splice(from, 1);
  list.splice(to, 0, item);
}

export function addRole(manifest, published, description) {
  const taken = [...manifest.roles, ...(published.manifest?.roles ?? [])].map((role) => role.name.split(".")[1]);
  const role = { name: `${manifest.name}.${freeName(description, { ...ROLE, taken })}`, description };
  manifest.roles.push(role);
  return role;
}

function replaceRole(manifest, old, fresh) {
  for (const rules of [...manifest.entities.map((entity) => entity.access), manifest.access ?? []]) {
    for (const rule of rules.filter((item) => item.roles)) {
      rule.roles = rule.roles.flatMap((role) => (role === old ? (fresh ?? []) : role));
    }
  }
  for (const action of manifest.entities.flatMap((entity) => entity.workflow?.actions ?? [])) {
    for (const doer of action.by.filter((item) => item.roles)) {
      doer.roles = doer.roles.flatMap((role) => (role === old ? (fresh ?? []) : role));
    }
    action.by = action.by.filter((doer) => !doer.roles || doer.roles.length > 0);
  }
  for (const doing of manifest.entities.flatMap((entity) => entity.automations ?? []).flatMap((item) => item.do)) {
    for (const to of (doing.to ?? []).filter((item) => item.roles)) {
      to.roles = to.roles.flatMap((role) => (role === old ? (fresh ?? []) : role));
    }
    doing.to &&= doing.to.filter((to) => !to.roles || to.roles.length > 0);
  }
  for (const field of manifest.entities.flatMap((entity) => entity.fields)) {
    if (field.role === old) {
      field.role = fresh;
    }
    for (const part of LIMITS.filter((name) => field[name])) {
      const left = field[part].flatMap((role) => (role === old ? (fresh ?? []) : role));
      // Danh sách trống nghĩa là ai cũng được, nên giữ vai trò đã xóa để người soạn chọn lại
      field[part] = left.length > 0 ? left : field[part];
    }
    tidy(field);
  }
  mapRoles(manifest, old, fresh);
}

export function describeRole(manifest, published, role, description) {
  role.description = description;
  if (published.role(role.name)) {
    return;
  }
  const taken = [...manifest.roles.filter((item) => item !== role), ...(published.manifest?.roles ?? [])].map((item) => item.name.split(".")[1]);
  const old = role.name;
  role.name = `${manifest.name}.${freeName(description, { ...ROLE, taken })}`;
  replaceRole(manifest, old, role.name);
}

export function dropRole(manifest, role) {
  manifest.roles = manifest.roles.filter((item) => item !== role);
  replaceRole(manifest, role.name, null);
  for (const entity of manifest.entities) {
    entity.access = entity.access.filter((rule) => rule.roles.length > 0);
  }
}

const scopeOf = (rule) => (rule.own ? "own" : rule.unit ? "unit" : rule.person ? `person:${rule.person}` : "all");
const partsOfScope = (scope) => (scope === "all" ? {} : scope.startsWith("person:") ? { person: scope.slice(7) } : { [scope]: true });

export const scopesOf = (entity) => [
  { scope: "all", title: "Mọi dòng", short: "Mọi dòng" },
  { scope: "own", title: "Dòng của mình", short: "Của mình" },
  { scope: "unit", title: "Dòng của người cùng đơn vị", short: "Cùng đơn vị" },
  ...entity.fields
    .filter((field) => field.type === "person")
    .map((field) => ({ scope: `person:${field.name}`, title: `Dòng có mình ở ${field.title}`, short: `Mình ở ${field.title}` })),
];

export function rightsOf(entity, role) {
  const found = {};
  for (const rule of entity.access.filter((item) => item.roles.includes(role))) {
    const allowed = new Set(rule.allow);
    if (allowed.has("update") || allowed.has("delete")) {
      allowed.add("read");
    }
    for (const right of allowed) {
      const scope = right === "create" && rule.own ? "all" : scopeOf(rule);
      found[right] = [...new Set([...(found[right] ?? []), scope])];
    }
  }
  return widest(entity, found);
}

function widest(entity, rights) {
  const order = scopesOf(entity).map(({ scope }) => scope);
  const found = Object.entries(rights).filter(([, scopes]) => scopes?.length > 0);
  return Object.fromEntries(found.map(([right, scopes]) => [right, scopes.includes("all") ? ALL : order.filter((scope) => scopes.includes(scope))]));
}

export function changedRights(entity, rights, right, scope, checked) {
  const next = Object.fromEntries(RIGHTS.map((name) => [name, new Set(rights[name])]));
  if (checked) {
    next[right].add(scope);
  } else {
    (right === "read" ? SEEING : [right]).forEach((name) => next[name].delete(scope));
  }
  if (!next.read.has("all")) {
    SEEING.forEach((name) => next[name].forEach((item) => next.read.add(item)));
  }
  return widest(entity, Object.fromEntries(RIGHTS.map((name) => [name, [...next[name]]])));
}

export function levelOf(rights) {
  return LEVELS.find((item) => RIGHTS.every((right) => item.rights[right]?.join() === rights[right]?.join()))?.level ?? "custom";
}

export function giveRights(manifest, entity, role, rights) {
  const rules = [];
  for (const { name } of manifest.roles) {
    const given = name === role ? rights : rightsOf(entity, name);
    const groups = scopesOf(entity).map(({ scope }) => ({ scope, allow: RIGHTS.filter((right) => given[right]?.includes(scope)) }));
    const [all, own] = groups;
    if (own.allow.length > 0 && all.allow.join() === "create") {
      own.allow = RIGHTS.filter((right) => right === "create" || own.allow.includes(right));
      all.allow = [];
    }
    for (const { scope, allow } of groups.filter((group) => group.allow.length > 0)) {
      const same = rules.find((rule) => scopeOf(rule) === scope && rule.allow.join() === allow.join());
      if (same) {
        same.roles.push(name);
      } else {
        rules.push({ roles: [name], allow, ...partsOfScope(scope) });
      }
    }
  }
  entity.access = rules;
}

export function sameApp(first, second) {
  const ordered = (value) => {
    if (Array.isArray(value)) {
      return value.map(ordered);
    }
    if (value && typeof value === "object") {
      return Object.fromEntries(Object.keys(value).sort().map((key) => [key, ordered(value[key])]));
    }
    return value;
  };
  const text = ({ version, $schema, ...rest }) => JSON.stringify(ordered(rest));
  return Boolean(first && second) && text(first) === text(second);
}
