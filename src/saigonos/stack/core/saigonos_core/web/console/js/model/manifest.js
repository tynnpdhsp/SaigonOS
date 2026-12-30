// SPDX-License-Identifier: Apache-2.0
import { freeName } from "../../../shared/js/utils/names.js";
import { LIMITED, MEASURED, NAMING, typeOf, UNIQUE } from "./types.js";

export const ENTITY_LIMIT = 40;
export const FIELD_LIMIT = 60;
const RIGHTS = ["read", "create", "update", "delete"];
const ENTITY = { length: 28, fallback: "bang" };
const FIELD = { length: 26, fallback: "truong" };
const CHOICE = { length: 26, fallback: "lua_chon" };
const ROLE = { length: 31, fallback: "vai-tro", mark: "-" };
const USED_BY_CORE = [
  ...["id", "owner", "owner_name", "created_at", "updated_at", "search_text"],
  ...["select", "order", "limit", "offset", "columns", "on_conflict", "and", "or", "not"],
];

export const LEVELS = [
  { level: "none", title: "Không được xem", rights: {} },
  { level: "read", title: "Chỉ xem", rights: { read: "all" } },
  { level: "own", title: "Dòng của mình", rights: { read: "own", create: "all", update: "own", delete: "own" } },
  { level: "read-own", title: "Xem hết, sửa dòng của mình", rights: { read: "all", create: "all", update: "own", delete: "own" } },
  { level: "all", title: "Toàn quyền", rights: { read: "all", create: "all", update: "all", delete: "all" } },
];

export class Published {
  constructor(published) {
    this.version = published?.version ?? null;
    this.manifest = published?.manifest ?? null;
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

export function addEntity(manifest, published, title) {
  const roles = manifest.roles.map((role) => role.name);
  const access = roles.length > 0 ? [{ roles: roles.slice(0, 1), allow: [...RIGHTS] }] : [];
  if (roles.length > 1) {
    access.push({ roles: roles.slice(1), allow: ["read"] });
  }
  const entity = { name: entityName(manifest, published, title), title, fields: [{ name: "ten", title: "Tên", required: true }], access };
  manifest.entities.push(entity);
  return entity;
}

export function retitleEntity(manifest, published, entity, title) {
  entity.title = title;
  if (published.entity(entity.name)) {
    return;
  }
  const old = entity.name;
  entity.name = entityName(manifest, published, title, entity);
  for (const { fields } of manifest.entities) {
    for (const field of fields.filter((item) => item.entity === old)) {
      field.entity = entity.name;
    }
  }
}

export function dropEntity(manifest, entity) {
  manifest.entities = manifest.entities.filter((item) => item !== entity);
  for (const other of manifest.entities) {
    other.fields = other.fields.filter((field) => field.entity !== entity.name);
  }
}

export const linksTo = (manifest, entity) =>
  manifest.entities.filter((other) => other !== entity && other.fields.some((field) => field.entity === entity.name));

export function addField(manifest, entity, published, type) {
  const field = { name: "", title: "" };
  if (type !== "text") {
    field.type = type;
  }
  if (type === "choice") {
    field.choices = [];
  }
  if (type === "boolean") {
    field.required = true;
    field.default = false;
  }
  if (type === "reference") {
    const target = manifest.entities.find((item) => item !== entity) ?? entity;
    field.entity = target.name;
    field.title = target === entity ? "" : target.title;
  }
  field.name = fieldName(entity, published, field.title, field);
  entity.fields.push(field);
  return field;
}

export function retitleField(entity, published, field, title) {
  field.title = title;
  if (published.field(entity.name, field.name)) {
    return;
  }
  const old = field.name;
  field.name = fieldName(entity, published, title, field);
  if (entity.label === old) {
    entity.label = field.name;
  }
}

export function dropField(entity, field) {
  entity.fields = entity.fields.filter((item) => item !== field);
  if (entity.label === field.name) {
    delete entity.label;
  }
}

export function retypeField(entity, field, type) {
  const kept = { name: field.name, title: field.title, type, required: field.required, hint: field.hint };
  if (UNIQUE.has(type)) {
    kept.unique = field.unique;
  }
  if (LIMITED.has(type) && LIMITED.has(typeOf(field))) {
    Object.assign(kept, { min: field.min, max: field.max, default: field.default });
  }
  if (MEASURED.has(type) && MEASURED.has(typeOf(field))) {
    Object.assign(kept, { max_length: field.max_length, default: field.default });
  }
  for (const key of Object.keys(field)) {
    delete field[key];
  }
  Object.assign(field, kept);
  if (type === "text") {
    delete field.type;
  }
  if (type === "choice") {
    field.choices = [];
  }
  if (entity.label === field.name && !NAMING.has(type)) {
    delete entity.label;
  }
  tidy(field);
}

export function tidy(field) {
  for (const [key, value] of Object.entries(field)) {
    if (value === undefined || value === null || value === false || value === "") {
      if (key !== "title" && !(key === "default" && value === false)) {
        delete field[key];
      }
    }
  }
}

export function addChoice(field, title) {
  const value = freeName(title, { ...CHOICE, taken: field.choices.map((choice) => choice.value) });
  const choice = { value, title };
  field.choices.push(choice);
  return choice;
}

export function retitleChoice(field, choice, title, fixed) {
  choice.title = title;
  if (fixed) {
    return;
  }
  const old = choice.value;
  const taken = field.choices.filter((item) => item !== choice).map((item) => item.value);
  choice.value = freeName(title, { ...CHOICE, taken });
  if (field.default === old) {
    field.default = choice.value;
  }
}

export function dropChoice(field, choice) {
  field.choices = field.choices.filter((item) => item !== choice);
  if (field.default === choice.value) {
    delete field.default;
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

export function rightsOf(entity, role) {
  const found = {};
  for (const rule of entity.access.filter((item) => item.roles.includes(role))) {
    const allowed = new Set(rule.allow);
    if (allowed.has("update") || allowed.has("delete")) {
      allowed.add("read");
    }
    for (const right of allowed) {
      found[right] = rule.own && right !== "create" && found[right] !== "all" ? "own" : "all";
    }
  }
  return found;
}

export function levelOf(rights) {
  return LEVELS.find((item) => RIGHTS.every((right) => item.rights[right] === rights[right]))?.level ?? "custom";
}

export function giveRights(manifest, entity, role, rights) {
  const rules = [];
  for (const { name } of manifest.roles) {
    const given = name === role ? rights : rightsOf(entity, name);
    const own = RIGHTS.filter((right) => given[right] === "own");
    let all = RIGHTS.filter((right) => given[right] === "all");
    if (own.length > 0 && all.length === 1 && all[0] === "create") {
      own.splice(own[0] === "read" ? 1 : 0, 0, "create");
      all = [];
    }
    for (const [allow, mine] of [[all, false], [own, true]]) {
      if (allow.length === 0) {
        continue;
      }
      const same = rules.find((rule) => Boolean(rule.own) === mine && rule.allow.join() === allow.join());
      if (same) {
        same.roles.push(name);
      } else {
        rules.push({ roles: [name], allow, ...(mine ? { own: true } : {}) });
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
