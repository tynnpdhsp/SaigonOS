// SPDX-License-Identifier: Apache-2.0
class Entity {
  constructor(data, person) {
    Object.assign(this, data);
    this.person = person;
    this.rules = data.access.filter((rule) => rule.roles.some((role) => person.roles.has(role)));
  }

  can(right, row = null) {
    return this.rules.some(
      (rule) => rule.allow.includes(right) && (row === null || !rule.own || row.owner === this.person.id),
    );
  }

  field(name) {
    return this.fields.find((field) => field.name === name);
  }

  path(...parts) {
    return ["du-lieu", this.name, ...parts].join("/");
  }

  nameOf(row) {
    return row[this.label] === undefined || this.label === "id" ? `${this.title} số ${row.id}` : (row[this.label] ?? `Số ${row.id}`);
  }
}

export class Model {
  constructor(data, claims) {
    const person = { id: claims.sub, roles: new Set(claims.realm_access?.roles ?? []) };
    this.title = data.title;
    this.entities = data.entities.map((entity) => new Entity(entity, person));
  }

  entity(name) {
    return this.entities.find((entity) => entity.name === name);
  }

  links(target) {
    return this.entities
      .filter((entity) => entity.can("read"))
      .flatMap((entity) => entity.fields.filter((field) => field.entity === target.name).map((field) => ({ entity, field })));
  }
}

export function inner(title) {
  return /^\p{Lu}\p{Ll}/u.test(title) ? title.charAt(0).toLowerCase() + title.slice(1) : title;
}

export const alias = (field) => `${field.name}Row`;
