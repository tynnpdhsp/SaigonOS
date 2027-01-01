// SPDX-License-Identifier: Apache-2.0
import { cellText } from "./cells.js";
import { allHold } from "./conditions.js";
import { formulaValue } from "./formulas.js";
import { STATE } from "./flow.js";
import { alias } from "./model.js";
import { today } from "./moments.js";
import { changedIn } from "./figures.js";
import { pointsAt } from "./points.js";
import { logOf } from "./turns.js";

const ROUNDS = 5;
const PLACE = /\{([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?)\}/g;
const IMMEDIATE = new Set(["create", "change", "state"]);

// Bản xem thử không gọi service thật, nên ghi một kết quả mẫu
function sampleOf(field, service) {
  const samples = { integer: 1, number: 1, boolean: true, date: today(), datetime: new Date().toISOString(), choice: field.choices?.[0]?.value };
  return samples[field.type] ?? `Kết quả mẫu của service ${service}`.slice(0, field.max_length ?? undefined);
}

// Bản xem thử của các việc tự động: chạy khi thêm dòng, đổi trường và chuyển trạng thái
export function automation({ model, tables, crowd, readerOf, ledger, flow }) {
  const rowsOf = (entity) => (tables[entity.name] ??= []);

  function linkedRow(entity, row, name) {
    const field = entity.field(name);
    const found = rowsOf(model.entity(field.entity)).filter((item) => pointsAt(row[name], item.id));
    return field.many ? (row[name] ?? []).map((id) => found.find((item) => item.id === id)) : (found[0] ?? null);
  }

  function shown(entity, row, path) {
    const [name, inside] = path.split(".");
    if (inside) {
      const target = model.entity(entity.field(name).entity);
      const found = linkedRow(entity, row, name);
      return found ? shown(target, found, inside) : "";
    }
    const field = entity.field(name);
    if (field.name === "owner") {
      return row.owner_name ?? "";
    }
    return cellText(model, field, field.entity ? { ...row, [alias(field)]: linkedRow(entity, row, name) } : row) ?? "";
  }

  const filled = (entity, row, text) => (text ?? "").replace(PLACE, (_, path) => shown(entity, row, path));

  function receivers(entity, row, to) {
    return to.flatMap((item) => {
      if (item.own) {
        return [row.owner];
      }
      if (item.person) {
        return [row[item.person] ?? []].flat();
      }
      return crowd.filter((person) => item.roles.some((role) => person.roles.includes(role)) && (!item.unit || person.unit === row.owner_unit)).map((person) => person.id);
    });
  }

  function valueOf(entity, row, given, field) {
    if (given.clear) {
      return null;
    }
    if (given.row) {
      return field.many ? [row.id] : row.id;
    }
    if (given.copy) {
      return readerOf(entity, row).valueOf(given.copy);
    }
    if (given.formula) {
      return formulaValue({ ...given.read, decimals: field.decimals }, readerOf(entity, row).valueOf);
    }
    const { value } = given;
    const now = { date: ["today", today()], datetime: ["now", new Date().toISOString()], person: ["me", model.person.id] }[field.type];
    return now && value === now[0] ? (field.many ? [now[1]] : now[1]) : value;
  }

  const valuesOf = (entity, row, target, values) => Object.fromEntries(values.map((given) => [given.field, valueOf(entity, row, given, target.field(given.field))]));

  function perform(entity, row, doing) {
    if (doing.kind === "notify") {
      const log = logOf(tables);
      for (const to of new Set(receivers(entity, row, doing.to).filter(Boolean))) {
        log.notices.unshift({ id: `tin-${log.notices.length + 1}`, to, title: filled(entity, row, doing.title), body: filled(entity, row, doing.body) || null, link: entity.path(row.id), created_at: new Date().toISOString(), read_at: null });
      }
    } else if (doing.kind === "set") {
      const target = doing.link ? model.entity(entity.field(doing.link).entity) : entity;
      for (const id of [(doing.link ? row[doing.link] : row.id) ?? []].flat()) {
        ledger.change(target, id, valuesOf(entity, row, target, doing.values), true);
      }
    } else if (doing.kind === "add") {
      const target = model.entity(doing.table);
      ledger.add(target, valuesOf(entity, row, target, doing.values), true);
    } else if (doing.kind === "call") {
      const answers = (doing.results ?? []).map(({ field }) => [field, sampleOf(entity.field(field), doing.service)]);
      ledger.change(entity, row.id, Object.fromEntries(answers), true);
    } else {
      flow.go(entity, row.id, doing.action);
    }
  }

  function happened({ on }, entity, old, row) {
    if (on.event === "create") {
      return !old;
    }
    if (!old) {
      return false;
    }
    if (on.event === "state") {
      return old.state_at !== row.state_at && on.states.includes(row[STATE]);
    }
    const names = on.fields.length > 0 ? on.fields : entity.fields.map((field) => field.name);
    return changedIn(entity, names, old, row);
  }

  function due(before, done) {
    return model.entities.flatMap((entity) => {
      const old = new Map((before[entity.name] ?? []).map((row) => [row.id, row]));
      return entity.automations
        .filter((item) => IMMEDIATE.has(item.on.event))
        .flatMap((item) => rowsOf(entity).filter((row) => !done.has(`${entity.name}.${item.name}.${row.id}`) && happened(item, entity, old.get(row.id), row) && allHold(item.when, readerOf(entity, row))).map((row) => ({ entity, item, id: row.id })));
    });
  }

  return function run(before, settle) {
    const done = new Set();
    let last = before;
    for (let round = 0; round < ROUNDS; round += 1) {
      const found = due(last, done);
      if (found.length === 0) {
        return;
      }
      last = structuredClone(tables);
      for (const { entity, item, id } of found) {
        done.add(`${entity.name}.${item.name}.${id}`);
        const kept = structuredClone(tables);
        try {
          item.do.forEach((doing) => perform(entity, rowsOf(entity).find((row) => row.id === id), doing));
          settle(kept);
        } catch (error) {
          Object.assign(tables, kept);
          const { notices } = logOf(tables);
          notices.unshift({ id: `tin-${notices.length + 1}`, to: model.person.id, title: `Việc tự động ${item.title} bị lỗi`, body: error.message, link: null, created_at: new Date().toISOString(), read_at: null });
        }
      }
    }
  };
}
