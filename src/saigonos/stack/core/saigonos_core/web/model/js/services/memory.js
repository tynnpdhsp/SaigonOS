// SPDX-License-Identifier: Apache-2.0
import { ApiError } from "../../../shared/js/services/api.js";
import { plain } from "../../../shared/js/utils/names.js";
import { STATE } from "../utils/flow.js";
import { alias, isMany, nameOf, WHOLE } from "../utils/model.js";
import { ledger } from "../utils/ledger.js";
import { today } from "../utils/moments.js";
import { logOf } from "../utils/turns.js";

const LOST = "Không tìm thấy dữ liệu này.";
const NO_FILE = "File ở phần xem thử không có nội dung để mở.";
const SEARCHED = new Set(["text", "code"]);
const words = new Intl.Collator("vi", { numeric: false, sensitivity: "variant" });

function refuse(status, code, message) {
  throw new ApiError(status, message, { code, message });
}

function compare(first, second) {
  return typeof first === "string" ? words.compare(first, second) : Number(first) - Number(second);
}

export function memorySource(model, tables, changed, crowd = []) {
  const rowsOf = (entity) => (tables[entity.name] ??= []);
  const book = ledger(model, tables, refuse, crowd);
  const events = new Map();

  function seen(entity, row) {
    const copy = { ...row };
    for (const field of entity.fields.filter((item) => item.entity)) {
      const target = model.entity(field.entity);
      const found = target.can("read") ? rowsOf(target).find((item) => item.id === row[field.name]) : null;
      copy[alias(field)] = found && target.can("read", found) ? found : null;
    }
    if (entity.whole) {
      copy[WHOLE] = rowsOf(entity.whole).find((item) => item.id === row.parent) ?? null;
    }
    return copy;
  }

  const allowed = (entity, right, row) => entity.can(right, row) || (right === "read" && Boolean(entity.flow) && book.flow.seen(entity, row));

  const visible = (entity) =>
    rowsOf(entity)
      .map((row) => seen(entity, row))
      .filter((row) => allowed(entity, "read", row));

  function matches(entity, row, typed) {
    const texts = entity.fields.filter((field) => SEARCHED.has(field.type)).map((field) => row[field.name] ?? "");
    const text = plain(texts.join(" "));
    return typed.every((word) => text.includes(plain(word)));
  }

  function filtered(entity, row, [name, value]) {
    const field = entity.field(name);
    return field?.type === "multi_choice" || (field && isMany(field)) ? (row[name] ?? []).includes(value) : String(row[name]) === String(value);
  }

  function sorted(entity, rows, sort) {
    const name = sort?.replace(/^-/, "");
    const field = name && entity.field(name);
    const target = field?.entity && model.entity(field.entity);
    const column = field?.type === "person" ? nameOf(field) : name;
    const value = (row) => (target ? row[alias(field)]?.[target.label] : row[column]) ?? null;
    const down = sort?.startsWith("-") ? -1 : 1;
    return rows.sort((first, second) => {
      const [one, two] = field ? [value(first), value(second)] : [null, null];
      if (one === null || two === null || one === two) {
        return Number(one === null) - Number(two === null) || second.id - first.id;
      }
      return down * compare(one, two) || second.id - first.id;
    });
  }

  function own(entity, right, id) {
    const row = rowsOf(entity).find((item) => item.id === Number(id));
    if (!row || !allowed(entity, right, seen(entity, row))) {
      throw new Error(LOST);
    }
    return row;
  }

  function note(entity, before, after) {
    const key = `${entity.name}:${(after ?? before).id}`;
    const names = entity.fields.map((field) => (field.type === "person" ? nameOf(field) : field.name));
    const moved = names.filter((name) => before && after && JSON.stringify(before[name] ?? null) !== JSON.stringify(after[name] ?? null));
    if (before && after && moved.length === 0) {
      return;
    }
    const operation = before ? (after ? "UPDATE" : "DELETE") : "INSERT";
    const changes = operation === "UPDATE" ? Object.fromEntries(moved.map((name) => [name, [before[name] ?? null, after[name] ?? null]])) : null;
    events.set(key, [{ at: new Date().toISOString(), actor: model.person.name, operation, changes }, ...(events.get(key) ?? [])]);
  }

  function save(work) {
    const old = structuredClone(tables);
    const result = book.save(work);
    for (const entity of model.entities.filter((item) => !item.whole)) {
      const before = new Map((old[entity.name] ?? []).map((row) => [row.id, row]));
      rowsOf(entity).forEach((row) => note(entity, before.get(row.id) ?? null, row));
    }
    changed(tables);
    return result;
  }

  function saveLines(entity, id, lines) {
    for (const part of entity.lines.filter((item) => lines[item.name])) {
      const kept = new Set(lines[part.name].map((line) => line.id));
      tables[part.name] = rowsOf(part).filter((row) => row.parent !== id || kept.has(row.id));
      lines[part.name].forEach(({ id: line, ...values }, index) => {
        const place = { parent: id, position: index + 1 };
        if (line === undefined) {
          book.add(part, { ...values, ...place });
        } else {
          book.change(part, line, { ...values, ...place });
        }
      });
    }
  }

  return {
    async listRows(_, entity, { words: typed, filters, sort, page, size, waiting, watched }) {
      const kept = (row) => (!waiting || book.flow.waits(entity, row)) && (!watched || !entity.flow.state(row[STATE])?.end);
      const found = visible(entity).filter((row) => kept(row) && matches(entity, row, typed) && filters.every((filter) => filtered(entity, row, filter)));
      const from = (page - 1) * size;
      const soonest = (first, second) => compare(first.due_at ?? "9", second.due_at ?? "9") || compare(first.state_at, second.state_at) || first.id - second.id;
      const ordered = waiting || watched ? found.sort(soonest) : sorted(entity, found, sort);
      const rows = ordered.slice(from, from + size);
      return { rows: watched ? rows.map((row) => ({ ...row, waiting_for: book.flow.waitingFor(entity, row) || null })) : rows, total: found.length };
    },

    async turnsOf(entity, id) {
      return book.flow.turnsOf(entity, own(entity, "read", id));
    },

    async stepsOf(entity, id) {
      return book.flow.stepsOf(entity, own(entity, "read", id).id);
    },

    async act(entity, row, action, answer = {}) {
      own(entity, "read", row.id);
      return save(() => book.flow.act(entity, row.id, action, { ...answer, seen: row.updated_at }));
    },

    async pass(entity, row, person, note) {
      own(entity, "read", row.id);
      save(() => book.flow.pass(entity, row.id, person, note));
    },

    async rowOf(_, entity, id) {
      return seen(entity, own(entity, "read", id));
    },

    async linesOf(_, entity, id) {
      const found = visible(entity).filter((row) => row.parent === Number(id));
      return found.sort((first, second) => first.position - second.position || first.id - second.id);
    },

    async options(entity, typed) {
      const found = visible(entity).filter((row) => matches(entity, row, typed.split(/\s+/).filter(Boolean)));
      return sorted(entity, found, entity.label === "id" ? null : entity.label).slice(0, 20);
    },

    async people(entity, field, typed, _, most) {
      const wanted = typed.split(/\s+/).filter(Boolean).map(plain);
      const found = crowd.filter((person) => wanted.every((word) => plain(person.full_name).includes(word)) && (!field.role || person.roles.includes(field.role)));
      return found.toSorted((first, second) => words.compare(first.full_name, second.full_name)).slice(0, most);
    },

    async colleagues(typed) {
      const wanted = typed.split(/\s+/).filter(Boolean).map(plain);
      const found = crowd.filter((person) => person.id !== model.person.id && wanted.every((word) => plain(person.full_name).includes(word)));
      return found.toSorted((first, second) => words.compare(first.full_name, second.full_name)).slice(0, 20);
    },

    async commentsOf(entity, id) {
      const row = own(entity, "read", id);
      return logOf(tables).comments.filter((item) => item.table === entity.name && item.row === row.id).map((item) => ({ ...item, mine: item.author === model.person.id }));
    },

    async addComment(entity, id, { body, mentions, files }) {
      const row = own(entity, "read", id);
      const log = logOf(tables);
      const named = crowd.filter((person) => mentions.includes(person.id));
      log.comments.push({ id: (log.comments.at(-1)?.id ?? 0) + 1, table: entity.name, row: row.id, author: model.person.id, author_name: model.person.name, body, mentions: named, files, created_at: new Date().toISOString() });
      for (const to of new Set([...mentions, row.owner].filter((person) => person !== model.person.id))) {
        const title = mentions.includes(to) ? `${model.person.name} nhắc tới bạn trong một trao đổi` : `${model.person.name} trao đổi ở dữ liệu của bạn`;
        log.notices.unshift({ id: `tin-${log.notices.length + 1}`, to, title, body, link: entity.path(row.id), created_at: new Date().toISOString(), read_at: null });
      }
      changed(tables);
    },

    async dropComment(_, { id }) {
      const log = logOf(tables);
      log.comments = log.comments.filter((item) => item.id !== id);
      changed(tables);
    },

    async delegationsOf() {
      const nameOf = (id) => crowd.find((person) => person.id === id)?.full_name;
      const mine = logOf(tables).delegations.filter((item) => !item.ended && [item.giver, item.receiver].includes(model.person.id));
      return mine.map((item) => ({ ...item, giver_name: nameOf(item.giver), receiver_name: nameOf(item.receiver), given: item.giver === model.person.id, active: item.from_day <= today() }));
    },

    async addDelegation({ receiver, from_day: from, to_day: to, note }) {
      if (from < today() || to < from) {
        throw new Error("Khoảng ngày ủy quyền bắt đầu từ hôm nay trở đi và dài tối đa một năm.");
      }
      const log = logOf(tables);
      log.delegations.push({ id: log.delegations.length + 1, giver: model.person.id, receiver, from_day: from, to_day: to, note, ended: false });
      changed(tables);
    },

    async endDelegation(id) {
      logOf(tables).delegations.find((item) => item.id === id).ended = true;
      changed(tables);
    },

    async noticesOf(limit) {
      return logOf(tables).notices.filter((notice) => notice.to === model.person.id).slice(0, limit);
    },

    async readNotice({ id }) {
      logOf(tables).notices.find((notice) => notice.id === id).read_at = new Date().toISOString();
      changed(tables);
    },

    async readAll() {
      logOf(tables).notices.filter((notice) => notice.to === model.person.id).forEach((notice) => (notice.read_at ??= new Date().toISOString()));
      changed(tables);
    },

    async historyOf(entity, id) {
      const row = own(entity, "read", id);
      const first = { at: row.created_at, actor: row.owner_name, operation: "INSERT", changes: null };
      const noted = events.get(`${entity.name}:${row.id}`) ?? [];
      return noted.at(-1)?.operation === "INSERT" ? noted : [...noted, first];
    },

    async uploadFile({ name, type, size }) {
      return { id: `file-${Date.now()}-${name}`, name, type, size };
    },

    async fileUrl() {
      throw new Error(NO_FILE);
    },

    async addRows(entity, rows) {
      save(() => rows.forEach((values) => book.add(entity, values)));
    },

    async createRow(entity, values, lines = {}) {
      const id = save(() => {
        const row = book.add(entity, values);
        saveLines(entity, row.id, lines);
        return row.id;
      });
      return entity.can("read") ? id : null;
    },

    async updateRow(entity, row, values, lines = {}) {
      own(entity, "update", row.id);
      save(() => {
        book.change(entity, row.id, values);
        saveLines(entity, row.id, lines);
      });
    },

    async deleteRow(entity, row) {
      const kept = own(entity, "delete", row.id);
      save(() => {
        tables[entity.name] = rowsOf(entity).filter((item) => item !== kept);
        for (const part of entity.lines) {
          tables[part.name] = rowsOf(part).filter((item) => item.parent !== kept.id);
        }
        for (const other of model.entities) {
          for (const field of other.fields.filter((item) => item.entity === entity.name)) {
            if (rowsOf(other).some((item) => item[field.name] === kept.id)) {
              const rule = `${other.name}_${field.name}_ref`;
              refuse(409, "23503", `update or delete on table "${entity.name}" violates foreign key constraint "${rule}"`);
            }
          }
        }
      });
    },
  };
}
