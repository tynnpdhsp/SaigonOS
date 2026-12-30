// SPDX-License-Identifier: Apache-2.0
import { fullName } from "../../../shared/js/utils/format.js";
import { Flow, STATE } from "./flow.js";

const NAME_LENGTH = 80;
const CODES = new Set(["text", "integer"]);
const COMPUTED = new Set(["code", "formula", "rollup"]);
const KINDS = { long_text: "text", code: "text", choice: "text", integer: "number", reference: "link", multi_choice: "list" };
const MAKER = { name: "owner", title: "Người tạo", type: "person" };

export const isMany = (field) => field.type === "person" && field.many;
export const kindOf = (field) => field.result ?? (isMany(field) ? "people" : (KINDS[field.type] ?? field.type));
export const isComputed = (field) => COMPUTED.has(field.type);
export const alias = (field) => `${field.name}Row`;
export const nameOf = (field) => `${field.name}_name`;
export const WHOLE = "wholeRow";

export function inner(title) {
  return /^\p{Lu}\p{Ll}/u.test(title) ? title.charAt(0).toLowerCase() + title.slice(1) : title;
}

function shortened(text) {
  const [first] = text.split("\n");
  return first.length > NAME_LENGTH || first !== text ? `${first.slice(0, NAME_LENGTH).trimEnd()}…` : text;
}

class Entity {
  constructor(data, person, model) {
    Object.assign(this, data);
    this.person = person;
    this.model = model;
    this.rights = data.access.filter((rule) => rule.roles.some((role) => person.roles.has(role)));
    this.code = data.fields.find((field) => field.name !== data.label && (field.type === "code" || (field.unique && CODES.has(field.type))))?.name;
    this.naming = [...new Set(["id", data.label, this.code].filter(Boolean))];
    this.flow = data.workflow ? new Flow(data.workflow) : null;
  }

  get whole() {
    return this.part_of ? this.model.entity(this.part_of) : null;
  }

  get lines() {
    return this.parts.map((name) => this.model.entity(name));
  }

  can(right, row = null) {
    if (this.whole) {
      return this.whole.can(right === "read" ? "read" : "update", row && (row[WHOLE] ?? {}));
    }
    if (this.flow && row && (right === "update" || right === "delete") && !this.flow.state(row[STATE])?.editable) {
      return false;
    }
    if (right === "read" && row === null && this.flow?.concerns(this.person)) {
      return true;
    }
    return this.rights.some((rule) => rule.allow.includes(right) && (row === null || this.within(rule, row)));
  }

  within({ own, unit, person }, row) {
    const { id, unit: mine } = this.person;
    const named = person && (isMany(this.field(person)) ? (row[person] ?? []).includes(id) : row[person] === id);
    return (!own || row.owner === id) && (!unit || (Boolean(mine) && row.owner_unit === mine)) && (!person || named);
  }

  edits(field) {
    return field.editors.length === 0 || field.editors.some((role) => this.person.roles.has(role));
  }

  field(name) {
    return name === MAKER.name ? MAKER : (this.fields.find((field) => field.name === name) ?? (name === STATE && this.flow ? this.flow.field : undefined));
  }

  kindAt(path) {
    const [name, inside] = path.split(".");
    const field = this.field(name);
    return kindOf(inside ? this.model.entity(field.entity).field(inside) : field);
  }

  columnsFor(field) {
    const target = this.model.entity(field.entity);
    const inside = (this.linked[field.name] ?? []).flatMap((name) => (target.field(name).type === "person" ? [name, `${name}_name`] : [name]));
    return [...new Set([...target.naming, ...inside])];
  }

  path(...parts) {
    return ["du-lieu", this.name, ...parts].join("/");
  }

  pathOf(row) {
    return this.whole ? this.whole.path(row.parent) : this.path(row.id);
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
    const person = { id: claims.sub, name: fullName(claims), unit: claims.unit ?? null, roles: new Set(claims.realm_access?.roles ?? []) };
    this.person = person;
    this.title = data.title;
    this.entities = data.entities.map((entity) => new Entity(entity, person, this));
  }

  entity(name) {
    return this.entities.find((entity) => entity.name === name);
  }

  // Ứng dụng có gửi thông báo cho người dùng
  get tells() {
    return this.entities.some((entity) => entity.flow || entity.comments);
  }

  flows() {
    return this.entities.filter((entity) => entity.flow && (entity.can("read") || entity.can("create")));
  }

  // Người chỉ xem được dòng của mình đã thấy trạng thái ở từng dòng nên không cần trang theo dõi
  watched() {
    return this.entities.filter((entity) => entity.flow && entity.rights.some((rule) => rule.allow.includes("read") && !rule.own && !rule.person));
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
