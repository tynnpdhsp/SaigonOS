// SPDX-License-Identifier: Apache-2.0
import { ApiError } from "../../../shared/js/services/api.js";
import { plain } from "../../../shared/js/utils/names.js";
import { holdsFilter } from "../utils/filters.js";
import { same } from "../utils/figures.js";
import { STATE } from "../utils/flow.js";
import { tidy } from "../utils/formulas.js";
import { alias, Entity, nameOf, WHOLE } from "../utils/model.js";
import { ledger } from "../utils/ledger.js";
import { dayOf, today } from "../utils/moments.js";
import { span } from "../utils/periods.js";
import { pointsAt } from "../utils/points.js";
import { logOf } from "../utils/turns.js";

const LOST = "Không tìm thấy dữ liệu này.";
const NOT_KEPT = "Không tìm thấy dữ liệu đã xóa này. Dữ liệu đã được khôi phục hoặc đã quá 30 ngày.";
const CHANGED = "Dữ liệu này vừa được sửa hoặc xóa ở nơi khác. Hãy mở lại trang rồi làm lại.";
const NOT_FOUND = "Không tìm thấy dữ liệu có giá trị này";
const NO_FILE = "File ở phần xem thử không có nội dung để mở.";
const SEARCHED = new Set(["text", "code"]);
const words = new Intl.Collator("vi", { numeric: false, sensitivity: "variant" });

function refuse(status, code, message) {
  throw new ApiError(status, message, { code, message });
}

function compare(first, second) {
  return typeof first === "string" ? words.compare(first, second) : Number(first) - Number(second);
}

// Màn hình chỉ biết các trường người dùng được xem, còn ở đây cần mọi trường để tính và kiểm tra như máy chủ
const withFull = (model, source) =>
  Object.fromEntries(Object.entries(source).map(([name, work]) => [name, (...given) => work(...given.map((item) => (item instanceof Entity ? model.entity(item.name) : item)))]));

export function memorySource({ full: model }, tables, changed, crowd = []) {
  const rowsOf = (entity) => (tables[entity.name] ??= []);
  const book = ledger(model, tables, refuse, crowd);
  const events = new Map();

  function seen(entity, row) {
    const blind = entity.fields.filter((field) => !entity.sees(field)).flatMap((field) => [field.name, nameOf(field)]);
    const copy = { ...row, ...Object.fromEntries(blind.map((name) => [name, null])) };
    for (const field of entity.fields.filter((item) => item.entity)) {
      const target = model.entity(field.entity);
      const found = [copy[field.name] ?? []].flat().map((id) => rowsOf(target).find((item) => item.id === id)).filter((item) => item && target.can("read", item));
      copy[alias(field)] = target.can("read") && field.many ? found : (found[0] ?? null);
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

  function found(entity, typed, filters) {
    const limits = filters.map((filter) => [entity.kindAt(filter[0]), filter]);
    return visible(entity).filter((row) => matches(entity, row, typed) && limits.every(([kind, filter]) => holdsFilter(kind, row[filter[0]] ?? null, filter)));
  }

  function orderBy(entity, item) {
    const name = item.replace(/^-/, "");
    const field = entity.shown(name);
    const target = field.entity && model.entity(field.entity);
    const column = field.type === "person" ? nameOf(field) : name;
    const value = (row) => (target ? row[alias(field)]?.[target.label] : row[column]) ?? null;
    const down = item.startsWith("-") ? -1 : 1;
    return (first, second) => {
      const [one, two] = [value(first), value(second)];
      return one === null || two === null ? Number(one === null) - Number(two === null) : down * compare(one, two);
    };
  }

  function sorted(entity, rows, sort) {
    const orders = sort.map((item) => orderBy(entity, item));
    return rows.sort((first, second) => orders.reduce((result, order) => result || order(first, second), 0) || second.id - first.id);
  }

  function keyOf(entity, row, { field, each }) {
    const value = row[field] ?? null;
    return value === null || !each ? value : span(each, value.length === 10 ? value : dayOf(value))[0];
  }

  function measured(rows, { take, field }) {
    if (take === "count") {
      return rows.length;
    }
    const values = rows.map((row) => row[field] ?? null).filter((value) => value !== null);
    if (take === "sum" || take === "avg") {
      const sum = values.reduce((total, value) => tidy(total + value), 0);
      return values.length === 0 ? null : take === "sum" ? sum : sum / values.length;
    }
    const side = take === "min" ? -1 : 1;
    return values.reduce((best, value) => (best === null || side * compare(value, best) > 0 ? value : best), null);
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

  const source = {
    async listRows(_, entity, { words: typed, filters, sort, page, size, waiting, watched }) {
      const kept = (row) => (!waiting || book.flow.waits(entity, row)) && (!watched || !entity.flow.state(row[STATE])?.end);
      const rowsFound = found(entity, typed, filters).filter(kept);
      const from = (page - 1) * size;
      const soonest = (first, second) => compare(first.due_at ?? "9", second.due_at ?? "9") || compare(first.state_at, second.state_at) || first.id - second.id;
      const ordered = waiting || watched ? rowsFound.sort(soonest) : sorted(entity, rowsFound, sort);
      const rows = ordered.slice(from, from + size);
      return { rows: watched ? rows.map((row) => ({ ...row, waiting_for: book.flow.waitingFor(entity, row) || null })) : rows, total: rowsFound.length };
    },

    async figures(entity, { words: typed, filters, by, take }) {
      const groups = new Map();
      for (const row of found(entity, typed, filters)) {
        const keys = by.map((side) => keyOf(entity, row, side));
        const group = JSON.stringify(keys);
        groups.set(group, { keys, rows: [...(groups.get(group)?.rows ?? []), row] });
      }
      const kept = by.length === 0 ? [{ keys: [], rows: found(entity, typed, filters) }] : [...groups.values()];
      return kept.map(({ keys, rows }) => [...keys, ...take.map((part) => measured(rows, part))]);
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
      const parents = new Set([id].flat().map(Number));
      const found = visible(entity).filter((row) => parents.has(row.parent));
      return found.sort((first, second) => first.position - second.position || first.id - second.id);
    },

    async options(entity, typed) {
      return sorted(entity, found(entity, typed.split(/\s+/).filter(Boolean), []), entity.label === "id" ? [] : [entity.label]).slice(0, 20);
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
      const hidden = new Set(entity.fields.filter((field) => !entity.sees(field)).flatMap((field) => [field.name, nameOf(field)]));
      const noted = (events.get(`${entity.name}:${row.id}`) ?? [])
        .map((event) => ({ ...event, changes: event.changes && Object.fromEntries(Object.entries(event.changes).filter(([name]) => !hidden.has(name))) }))
        .filter(({ changes }) => !changes || Object.keys(changes).length > 0);
      return noted.at(-1)?.operation === "INSERT" ? noted : [...noted, first];
    },

    async uploadFile({ name, type, size }) {
      return { id: `file-${Date.now()}-${name}`, name, type, size };
    },

    async fileUrl() {
      throw new Error(NO_FILE);
    },

    async importRows(entity, key, items) {
      return items.map(({ key: value, data, lines }) => {
        try {
          const row = key !== null && value !== null ? visible(entity).find((item) => String(item[key]) === String(value)) : null;
          if (row && !entity.can("update", row)) {
            refuse(409, "PT409", CHANGED);
          }
          if (!row && key !== null && value !== null && !(key in data)) {
            refuse(404, "PT404", NOT_FOUND);
          }
          const changed = !row || lines !== undefined || Object.entries(data).some(([name, given]) => name !== key && !same(entity.field(name), given, row[name]));
          if (changed) {
            save(() => {
              const { id } = row ? book.change(entity, row.id, data) : book.add(entity, data);
              saveLines(entity, id, lines ?? {});
            });
          }
          return { done: row ? (changed ? "changed" : "same") : "added" };
        } catch (error) {
          if (!(error instanceof ApiError)) {
            throw error;
          }
          return { code: error.data.code, message: error.message };
        }
      });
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

    async patchRow(entity, row, values) {
      own(entity, "update", row.id);
      save(() => book.change(entity, row.id, values));
    },

    async screensOf() {
      return logOf(tables).screens?.[model.person.id] ?? {};
    },

    async keepScreen(place, settings) {
      const log = logOf(tables);
      log.screens = { ...log.screens, [model.person.id]: { ...log.screens?.[model.person.id], [place]: settings } };
      changed(tables);
    },

    async deleteRow(entity, row) {
      const kept = own(entity, "delete", row.id);
      const lines = Object.fromEntries(entity.lines.map((part) => [part.name, rowsOf(part).filter((item) => item.parent === kept.id)]));
      save(() => {
        logOf(tables).deleted.unshift(structuredClone({ table: entity.name, row: kept, lines, deleted_at: new Date().toISOString(), deleted_name: model.person.name }));
        tables[entity.name] = rowsOf(entity).filter((item) => item !== kept);
        for (const part of entity.lines) {
          tables[part.name] = rowsOf(part).filter((item) => item.parent !== kept.id);
        }
        for (const other of model.entities) {
          for (const field of other.fields.filter((item) => item.entity === entity.name)) {
            if (rowsOf(other).some((item) => pointsAt(item[field.name], kept.id))) {
              const rule = `${other.name}_${field.name}_ref`;
              refuse(409, "23503", `update or delete on table "${entity.name}" violates foreign key constraint "${rule}"`);
            }
          }
        }
      });
      note(entity, kept, null);
    },

    async deletedRows(entity, page, size) {
      const found = logOf(tables).deleted.filter((item) => item.table === entity.name && entity.can("delete", item.row));
      const rows = found.slice((page - 1) * size, page * size).map(({ row, deleted_at: at, deleted_name: by }) => ({ item: row.id, title: entity.nameOf(row), owner_name: row.owner_name, deleted_at: at, deleted_name: by }));
      return { rows, total: found.length };
    },

    async restoreRow(entity, { item: id }) {
      const kept = logOf(tables).deleted.find(({ table, row }) => table === entity.name && row.id === id && entity.can("delete", row));
      if (!kept) {
        refuse(404, "PT404", NOT_KEPT);
      }
      save(() => {
        const { row, lines } = structuredClone(kept);
        book.restore(entity, row);
        entity.lines.forEach((part) => lines[part.name].forEach((line) => book.restore(part, line)));
        logOf(tables).deleted = logOf(tables).deleted.filter((other) => other !== kept);
      });
      events.get(`${entity.name}:${id}`)[0].operation = "RESTORE";
      return id;
    },
  };
  return withFull(model, source);
}
