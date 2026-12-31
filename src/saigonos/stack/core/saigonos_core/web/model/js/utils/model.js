// SPDX-License-Identifier: Apache-2.0
import { fullName } from "../../../shared/js/utils/format.js";
import { inner } from "../../../shared/js/utils/names.js";
import { Flow, STATE } from "./flow.js";
import { keptFields, sees, sighted } from "./sight.js";

const NAME_LENGTH = 80;
const CODES = new Set(["text", "integer"]);
const COMPUTED = new Set(["code", "formula", "rollup"]);
const KINDS = { long_text: "text", code: "text", choice: "text", integer: "number", reference: "link", multi_choice: "list" };
const MANY = { person: "people", reference: "links" };
const MAKER = { name: "owner", title: "Người tạo", type: "person" };
const MADE = [
  { name: "id", title: "Số", type: "integer" },
  { name: "owner_unit", title: "Đơn vị", type: "text" },
  { name: "created_at", title: "Lúc tạo", type: "datetime" },
  { name: "updated_at", title: "Lúc sửa", type: "datetime" },
];
const FLOWING = [
  { name: "state_at", title: "Lúc tới trạng thái", type: "datetime" },
  { name: "due_at", title: "Hạn xử lý", type: "datetime" },
];

export const isMany = (field) => Boolean(field.many) && field.type in MANY;
export const kindOf = (field) => field.result ?? (isMany(field) ? MANY[field.type] : (KINDS[field.type] ?? field.type));
export const isComputed = (field) => COMPUTED.has(field.type);
export const alias = (field) => `${field.name}Row`;
export const nameOf = (field) => `${field.name}_name`;
export const WHOLE = "wholeRow";

const EVERY = "~";
const WHOLE_LIST = { name: "", kind: "list", roles: [], columns: [], where: [], sort: [], totals: [], edit: false };

function shortened(text) {
  const [first] = text.split("\n");
  return first.length > NAME_LENGTH || first !== text ? `${first.slice(0, NAME_LENGTH).trimEnd()}…` : text;
}

export class Entity {
  constructor(data, person, model) {
    Object.assign(this, data);
    this.all ??= data.fields;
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

  sees(field) {
    return sees(field, this.person.roles);
  }

  // Form thêm dòng có cả các trường mà người nhập không xem lại được sau khi lưu
  get blank() {
    const fields = keptFields(this.all, (field) => this.sees(field) || (!isComputed(field) && this.edits(field)));
    return fields.length === this.fields.length ? this : Object.create(this, { fields: { value: fields } });
  }

  // Kể cả trường người này không được xem
  any(name) {
    return this.field(name) ?? this.all.find((field) => field.name === name);
  }

  field(name) {
    return name === MAKER.name ? MAKER : (this.fields.find((field) => field.name === name) ?? (name === STATE && this.flow ? this.flow.field : undefined));
  }

  // Màn hình hiện, lọc và gom nhóm được theo cả các cột do lõi tạo
  shown(name) {
    return this.field(name) ?? [...MADE, ...(this.flow ? FLOWING : [])].find((field) => field.name === name);
  }

  // Các màn hình mà người này thấy. Ứng dụng không khai thì có một danh sách mọi dòng
  get screens() {
    if (!this.seen) {
      const found = this.views.filter((view) => view.roles.length === 0 || view.roles.some((role) => this.person.roles.has(role)));
      this.seen = found.length > 0 ? found : [{ ...WHOLE_LIST, title: this.title }];
    }
    return this.seen;
  }

  // Danh sách không có bộ lọc riêng, để mở đúng các dòng tạo ra một số liệu
  get wholeList() {
    return this.screens.find((view) => view.kind === "list" && view.where.length === 0) ?? { ...WHOLE_LIST, name: EVERY, title: this.title };
  }

  screen(name) {
    return name === EVERY ? this.wholeList : (this.screens.find((view) => view.name === name) ?? this.screens[0]);
  }

  kindAt(path) {
    const [name, inside] = path.split(".");
    const field = this.shown(name);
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
  constructor(data, claims, every = false) {
    const person = { id: claims.sub, name: fullName(claims), unit: claims.unit ?? null, roles: new Set(claims.realm_access?.roles ?? []) };
    const shown = every ? data : sighted(data, person.roles);
    this.person = person;
    this.title = data.title;
    this.home = shown.home ?? [];
    this.menu = data.menu ?? [];
    this.entities = shown.entities.map((entity) => new Entity(entity, person, this));
    this.described = data;
    this.claims = claims;
  }

  // Mô hình có mọi trường, để phần xem thử tính toán và kiểm tra như máy chủ
  get full() {
    this.every ??= new Model(this.described, this.claims, true);
    return this.every;
  }

  entity(name) {
    return this.entities.find((entity) => entity.name === name);
  }

  // Ứng dụng có gửi thông báo cho người dùng
  get tells() {
    return this.entities.some((entity) => entity.tells);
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
