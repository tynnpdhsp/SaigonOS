// SPDX-License-Identifier: Apache-2.0
import { fullName } from "../../../shared/js/utils/format.js";

const NAME_LENGTH = 80;
const CODES = new Set(["text", "integer"]);

function shortened(text) {
  const [first] = text.split("\n");
  return first.length > NAME_LENGTH || first !== text ? `${first.slice(0, NAME_LENGTH).trimEnd()}…` : text;
}

class Entity {
  constructor(data, person) {
    Object.assign(this, data);
    this.person = person;
    this.rules = data.access.filter((rule) => rule.roles.some((role) => person.roles.has(role)));
    this.code = data.fields.find((field) => field.unique && field.name !== data.label && CODES.has(field.type))?.name;
    this.naming = [...new Set(["id", data.label, this.code].filter(Boolean))].join(",");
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
    const name = this.label === "id" ? null : row[this.label];
    return name ? shortened(name) : `${this.title} số ${row.id}`;
  }

  codeOf(row) {
    return this.code ? (row[this.code] ?? null) : null;
  }

  fullNameOf(row) {
    const code = this.codeOf(row);
    return code === null ? this.nameOf(row) : `${this.nameOf(row)} (${code})`;
  }

  mention(row) {
    const name = this.nameOf(row);
    return name === `${this.title} số ${row.id}` ? inner(name) : name;
  }
}

export class Model {
  constructor(data, claims) {
    const person = { id: claims.sub, name: fullName(claims), roles: new Set(claims.realm_access?.roles ?? []) };
    this.title = data.title;
    this.entities = data.entities.map((entity) => new Entity(entity, person));
  }

  entity(name) {
    return this.entities.find((entity) => entity.name === name);
  }

  links(target) {
    return this.entities
      .filter((entity) => entity.can("read"))
      .flatMap((entity) => {
        const fields = entity.fields.filter((field) => field.entity === target.name);
        const plain = fields.length === 1 && entity !== target;
        return fields.map((field) => ({ entity, field, title: plain ? entity.title : `${entity.title} theo ${inner(field.title)}` }));
      });
  }
}

export function inner(title) {
  return /^\p{Lu}\p{Ll}/u.test(title) ? title.charAt(0).toLowerCase() + title.slice(1) : title;
}

export const alias = (field) => `${field.name}Row`;
