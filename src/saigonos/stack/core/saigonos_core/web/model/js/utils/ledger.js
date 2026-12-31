// SPDX-License-Identifier: Apache-2.0
import { automation } from "./automate.js";
import { allHold } from "./conditions.js";
import { changedIn, figures, same, shownPart, takenFrom } from "./figures.js";
import { ordered } from "./formulas.js";
import { STATE } from "./flow.js";
import { isMany, kindOf, nameOf } from "./model.js";
import { dayOf, defaultOf } from "./moments.js";
import { pastOf } from "./pasts.js";
import { pointsAt } from "./points.js";
import { dueOf, logOf, turns } from "./turns.js";

const PASSES = 20;
const STOPS = { check: [400, "23514"], unique: [409, "23505"], no_overlap: [400, "23P01"] };

const GONE = "insert or update on table";
const notEditor = ({ title }) => `Vai trò của bạn không được nhập hoặc sửa trường ${title}.`;

const namesIn = (conditions) => conditions.flatMap(({ field, other }) => (other === undefined ? [field] : [field, other]));

function codeOf(pattern, number, day) {
  const [year, month] = day.split("-");
  return pattern.replace(/\{number:(\d)(?::year)?\}/, (_, digits) => String(number).padStart(Number(digits), "0")).replace("{year}", year).replace("{month}", month);
}

export function ledger(model, tables, refuse, crowd = []) {
  const rowsOf = (entity) => (tables[entity.name] ??= []);
  const linkedOf = (entity, row) => (name) => rowsOf(model.entity(entity.field(name).entity)).find((item) => item.id === row[name]) ?? null;

  function readerOf(entity, row) {
    const linked = linkedOf(entity, row);
    return {
      me: entity.person.id,
      kindOf: (path) => entity.kindAt(path),
      valueOf: (path) => (path.includes(".") ? (linked(path.split(".")[0])?.[path.split(".")[1]] ?? null) : (row[path] ?? null)),
    };
  }

  function compute(entity, before, row) {
    const found = figures(entity, { before, values: row, linked: linkedOf(entity, row), taken: (field) => row[field.name] ?? null });
    for (const field of entity.fields.filter((item) => item.type === "formula")) {
      row[field.name] = found.valueOf(field.name) ?? null;
    }
  }

  function taken(entity, field, row) {
    const source = model.entity(field.rollup.table);
    const { match } = field.rollup;
    const pairs = match.length > 0 ? match.map((pair) => [pair.to, row[pair.field]]) : [[field.rollup.link ?? "parent", row.id]];
    return takenFrom(
      field,
      rowsOf(source)
        .filter((item) => pairs.every(([name, value]) => value !== null && pointsAt(item[name], value)))
        .map((item) => readerOf(source, item)),
    );
  }

  function settle() {
    for (let pass = 0, moved = true; moved && pass < PASSES; pass += 1) {
      moved = false;
      for (const entity of model.entities) {
        const rollups = entity.fields.filter((field) => field.type === "rollup");
        for (const row of rollups.length > 0 ? rowsOf(entity) : []) {
          const before = { ...row };
          for (const field of rollups) {
            row[field.name] = taken(entity, field, row);
          }
          compute(entity, before, row);
          moved ||= entity.fields.some(({ name }) => (row[name] ?? null) !== (before[name] ?? null) && !Array.isArray(row[name]));
        }
      }
    }
  }

  function broken(entity, field, kind) {
    const name = `${entity.name}_${field.name}_${kind}`;
    if (kind === "unique") {
      refuse(409, "23505", `duplicate key value violates unique constraint "${name}"`);
    }
    refuse(400, "23514", `new row for relation "${entity.name}" violates check constraint "${name}"`);
  }

  function check(entity, row) {
    for (const field of entity.fields) {
      const value = row[field.name] ?? null;
      if (value === null) {
        if (field.required && !(field.show_when.length > 0)) {
          refuse(400, "23502", `null value in column "${field.name}" of relation "${entity.name}"`);
        }
        continue;
      }
      if (typeof value === "string" && field.max_length && value.length > field.max_length) {
        broken(entity, field, "text");
      }
      if (value < (field.min ?? -Infinity) || value > (field.max ?? Infinity)) {
        broken(entity, field, "range");
      }
      if (field.unique && rowsOf(entity).some((other) => other.id !== row.id && other[field.name] === value)) {
        broken(entity, field, "unique");
      }
    }
  }

  function stop(rule, message = rule.message) {
    const [status, code] = STOPS[message === rule.message ? rule.kind : "check"];
    refuse(status, code, message);
  }

  function twin(entity, rule, row) {
    const others = rowsOf(entity).filter((other) => other.id !== row.id && allHold(rule.when, readerOf(entity, other)));
    const alike = others.filter((other) => rule.fields.every((name) => (other[name] ?? null) !== null && other[name] === row[name]));
    if (rule.kind === "unique") {
      return alike.length > 0;
    }
    const kind = kindOf(entity.field(rule.start));
    const least = kind === "date" ? 1 : 0;
    const before = (first, second) => ordered(kind, first, second) < least;
    return alike.some((other) => other[rule.start] && other[rule.end] && before(other[rule.start], row[rule.end]) && before(row[rule.start], other[rule.end]));
  }

  function checkRule(entity, rule, before, row) {
    const names = [...namesIn(rule.when), ...namesIn(rule.check), ...rule.fields, rule.start, rule.end].filter(Boolean);
    const reader = readerOf(entity, row);
    if (!changedIn(entity, names, before, row)) {
      return;
    }
    if (rule.kind === "no_overlap" && row[rule.start] && row[rule.end]) {
      const [start, end] = [entity.field(rule.start), entity.field(rule.end)];
      const order = ordered(kindOf(start), row[rule.end], row[rule.start]);
      if (order < 0 || (order === 0 && kindOf(start) === "datetime")) {
        stop(rule, kindOf(start) === "datetime" ? `${end.title} phải sau ${start.title}.` : `${end.title} không được trước ${start.title}.`);
      }
    }
    if (allHold(rule.when, reader) && (rule.kind === "check" ? !allHold(rule.check, reader, true) : twin(entity, rule, row))) {
      stop(rule);
    }
  }

  function settled(before) {
    settle();
    for (const entity of model.entities.filter((item) => item.rules.length > 0)) {
      const old = new Map((before[entity.name] ?? []).map((row) => [row.id, row]));
      for (const row of rowsOf(entity)) {
        entity.rules.forEach((rule) => checkRule(entity, rule, old.get(row.id) ?? null, row));
      }
    }
  }

  function choose(entity, before, row) {
    for (const field of entity.fields.filter((item) => item.type === "person" && changedIn(entity, [item.name], before, row))) {
      const ids = [row[field.name] ?? []].flat();
      const names = ids.map((id) => crowd.find((person) => person.id === id)?.full_name);
      if (names.includes(undefined)) {
        refuse(409, "23503", `${GONE} "${entity.name}" violates foreign key constraint "${entity.name}_${field.name}_ref"`);
      }
      row[field.name] = ids.length === 0 ? null : isMany(field) ? ids : ids[0];
      row[nameOf(field)] = names.join(", ") || null;
    }
  }

  const lost = (entity, field) => refuse(409, "23503", `${GONE} "${entity.name}" violates foreign key constraint "${entity.name}_${field.name}_ref"`);
  const knows = (field, ids) => {
    const known = new Set(rowsOf(model.entity(field.entity)).map((item) => item.id));
    return ids.every((id) => known.has(id));
  };

  function point(entity, before, row) {
    for (const field of entity.fields.filter((item) => item.entity && item.many && changedIn(entity, [item.name], before, row))) {
      const ids = [...new Set(row[field.name] ?? [])];
      if (!knows(field, ids)) {
        lost(entity, field);
      }
      row[field.name] = ids.length > 0 ? ids : null;
    }
  }

  function guard(entity, before, row) {
    for (const field of entity.fields.filter((item) => !entity.edits(item))) {
      if (!same(field, row[field.name], before ? before[field.name] : defaultOf(field, entity.person))) {
        refuse(403, "42501", notEditor(field));
      }
    }
  }

  function put(entity, before, row, acting = false) {
    if (!acting) {
      guard(entity, before, row);
    }
    choose(entity, before, row);
    point(entity, before, row);
    const { hidden, values } = shownPart(entity, row, linkedOf(entity, row));
    for (const field of entity.fields.filter(({ name }) => hidden.has(name))) {
      row[field.name] = values[field.name];
    }
    const missing = entity.fields.find((field) => field.show_when.length > 0 && field.required && !hidden.has(field.name) && (row[field.name] ?? null) === null);
    if (missing) {
      refuse(400, "23502", `null value in column "${missing.name}" of relation "${entity.name}"`);
    }
    if (entity.flow) {
      row.due_at = before?.state_at === row.state_at && !changedIn(entity, [entity.flow.state(row[STATE]).deadline?.field].filter(Boolean), before, row) ? before.due_at : dueOf(entity, row);
      number(entity, row);
    }
    compute(entity, before, row);
    check(entity, row);
  }

  function number(entity, row, passed = [row[STATE]]) {
    for (const field of entity.fields.filter((item) => item.type === "code" && !row[item.name] && (!item.at || passed.includes(item.at)))) {
      const day = dayOf(field.at ? row.state_at : row.created_at);
      const used = new Set(rowsOf(entity).map((other) => other[field.name]));
      let next = 1;
      while (used.has(codeOf(field.pattern, next, day))) {
        next += 1;
      }
      row[field.name] = codeOf(field.pattern, next, day);
    }
  }

  function computeAll() {
    for (let pass = 0; pass < 3; pass += 1) {
      model.entities.forEach((entity) => rowsOf(entity).forEach((row) => compute(entity, null, row)));
      settle();
    }
  }

  // Dòng mẫu đang ở giữa quy trình cần có các bước đã qua
  function remember() {
    const { steps } = logOf(tables);
    const told = new Set(steps.map((step) => `${step.table}:${step.row}`));
    const known = steps.length;
    for (const entity of model.entities.filter((item) => item.flow)) {
      for (const row of rowsOf(entity).filter(({ id }) => !told.has(`${entity.name}:${id}`))) {
        const past = pastOf(entity, row, crowd, readerOf(entity, row));
        if (past.length > 0) {
          steps.push(...past);
          row.state_at = past.at(-1).at;
          row.updated_at = row.state_at;
          row.due_at = dueOf(entity, row);
        }
      }
      for (const row of rowsOf(entity)) {
        number(entity, row, [entity.flow.first.name, ...steps.filter((step) => step.table === entity.name && step.row === row.id).map((step) => step.to_state)]);
      }
    }
    return steps.length > known;
  }

  function started(entity, values) {
    const missing = entity.fields.filter((field) => !(field.name in values) && defaultOf(field, entity.person) !== null);
    return { ...values, ...Object.fromEntries(missing.map((field) => [field.name, defaultOf(field, entity.person)])) };
  }

  function change(entity, id, values, acting = false) {
    const blind = acting ? undefined : entity.fields.find((field) => field.name in values && !entity.sees(field));
    if (blind) {
      refuse(403, "42501", notEditor(blind));
    }
    const row = rowsOf(entity).find((item) => item.id === id);
    const before = { ...row };
    Object.assign(row, values, { updated_at: new Date().toISOString() });
    put(entity, before, row, acting);
    return row;
  }

  const flow = turns({ model, tables, refuse, crowd, readerOf, change: (entity, id, values) => change(entity, id, values, true) });

  function add(entity, values, acting = false) {
    const now = new Date().toISOString();
    const { person } = entity;
    const blank = Object.fromEntries(entity.fields.map((field) => [field.name, field.type === "rollup" && ["count", "sum"].includes(field.rollup.take) ? 0 : null]));
    const id = Math.max(0, ...rowsOf(entity).map((item) => item.id)) + 1;
    const start = entity.flow ? { [STATE]: entity.flow.first.name, state_at: now } : {};
    const row = { id, owner: person.id, owner_name: person.name, owner_unit: person.unit, created_at: now, updated_at: now, ...start, ...blank, ...started(entity, values) };
    number(entity, row);
    put(entity, null, row, acting);
    rowsOf(entity).push(row);
    if (entity.flow) {
      flow.entered(entity, row);
    }
    return row;
  }

  // Dòng khôi phục giữ mọi giá trị lúc xóa, coi như chưa từng bị xóa nên việc tự động không chạy lại
  let returned = [];

  function restore(entity, row) {
    const gone = entity.fields.find((field) => field.entity && !knows(field, [row[field.name] ?? []].flat()));
    if (gone) {
      lost(entity, gone);
    }
    check(entity, row);
    entity.rules.filter((rule) => rule.kind !== "check").forEach((rule) => checkRule(entity, rule, null, row));
    rowsOf(entity).push(row);
    returned.push([entity.name, structuredClone(row)]);
  }

  const withReturned = (before) =>
    returned.reduce((all, [name, row]) => ({ ...all, [name]: [...(all[name] ?? []), row] }), before);

  const automate = automation({ model, tables, crowd, readerOf, ledger: { add, change }, flow });

  return {
    flow,
    add,

    fill() {
      for (const entity of model.entities) {
        for (const row of rowsOf(entity)) {
          if (entity.flow) {
            row[STATE] ??= entity.flow.first.name;
            row.state_at ??= row.updated_at;
            row.due_at = dueOf(entity, row);
          }
          number(entity, row, []);
          Object.assign(row, shownPart(entity, row, linkedOf(entity, row)).values);
          choose(entity, null, row);
        }
      }
      computeAll();
      if (remember()) {
        computeAll();
      }
    },

    change,
    restore,

    save(work) {
      const kept = structuredClone(tables);
      returned = [];
      try {
        const result = work();
        settled(withReturned(kept));
        automate(withReturned(kept), settled);
        return result;
      } catch (error) {
        Object.assign(tables, kept);
        throw error;
      }
    },
  };
}
