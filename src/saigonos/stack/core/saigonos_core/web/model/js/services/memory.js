// SPDX-License-Identifier: Apache-2.0
import { ApiError } from "../../../shared/js/services/api.js";
import { alias } from "../utils/model.js";
import { plain } from "../../../shared/js/utils/names.js";

const LOST = "Không tìm thấy dữ liệu này.";
const words = new Intl.Collator("vi", { numeric: false, sensitivity: "variant" });

function refuse(status, code, message) {
  throw new ApiError(status, message, { code, message });
}

function broken(entity, field, kind) {
  const name = `${entity.name}_${field.name}_${kind}`;
  if (kind === "unique") {
    refuse(409, "23505", `duplicate key value violates unique constraint "${name}"`);
  }
  refuse(400, "23514", `new row for relation "${entity.name}" violates check constraint "${name}"`);
}

function compare(first, second) {
  return typeof first === "string" ? words.compare(first, second) : Number(first) - Number(second);
}

export function memorySource(model, tables, changed) {
  const rowsOf = (entity) => (tables[entity.name] ??= []);

  function seen(entity, row) {
    const copy = { ...row };
    for (const field of entity.fields.filter((item) => item.entity)) {
      const target = model.entity(field.entity);
      const found = target.can("read") ? rowsOf(target).find((item) => item.id === row[field.name]) : null;
      copy[alias(field)] = found && target.can("read", found) ? found : null;
    }
    return copy;
  }

  const visible = (entity) => rowsOf(entity).filter((row) => entity.can("read", row)).map((row) => seen(entity, row));

  function matches(entity, row, typed) {
    const texts = entity.fields.filter((field) => field.type === "text").map((field) => row[field.name] ?? "");
    const text = plain(texts.join(" "));
    return typed.every((word) => text.includes(plain(word)));
  }

  function sorted(entity, rows, sort) {
    const name = sort?.replace(/^-/, "");
    const field = name && entity.field(name);
    const target = field?.entity && model.entity(field.entity);
    const value = (row) => (target ? row[alias(field)]?.[target.label] : row[name]) ?? null;
    const down = sort?.startsWith("-") ? -1 : 1;
    return rows.sort((first, second) => {
      const [one, two] = field ? [value(first), value(second)] : [null, null];
      if (one === null || two === null || one === two) {
        return Number(one === null) - Number(two === null) || second.id - first.id;
      }
      return down * compare(one, two) || second.id - first.id;
    });
  }

  function check(entity, row) {
    for (const field of entity.fields) {
      const value = row[field.name] ?? null;
      if (value === null) {
        if (field.required) {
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

  function own(entity, right, id) {
    const row = rowsOf(entity).find((item) => item.id === Number(id));
    if (!row || !entity.can(right, row)) {
      throw new Error(LOST);
    }
    return row;
  }

  return {
    async listRows(_, entity, { words: typed, filters, sort, page, size }) {
      const found = visible(entity).filter(
        (row) => matches(entity, row, typed) && filters.every(([name, value]) => String(row[name]) === value),
      );
      const from = (page - 1) * size;
      return { rows: sorted(entity, found, sort).slice(from, from + size), total: found.length };
    },

    async rowOf(_, entity, id) {
      return seen(entity, own(entity, "read", id));
    },

    async options(entity, typed) {
      const found = visible(entity).filter((row) => matches(entity, row, typed.split(/\s+/).filter(Boolean)));
      return sorted(entity, found, entity.label === "id" ? null : entity.label).slice(0, 20);
    },

    async createRow(entity, values) {
      const rows = rowsOf(entity);
      const now = new Date().toISOString();
      const { person } = entity;
      const row = { id: Math.max(0, ...rows.map((item) => item.id)) + 1, owner: person.id, owner_name: person.name, created_at: now, updated_at: now, ...values };
      check(entity, row);
      rows.push(row);
      changed(tables);
      return entity.can("read") ? row.id : null;
    },

    async updateRow(entity, row, values) {
      const kept = own(entity, "update", row.id);
      check(entity, { ...kept, ...values });
      Object.assign(kept, values, { updated_at: new Date().toISOString() });
      changed(tables);
    },

    async deleteRow(entity, row) {
      const kept = own(entity, "delete", row.id);
      for (const other of model.entities) {
        for (const field of other.fields.filter((item) => item.entity === entity.name)) {
          if (rowsOf(other).some((item) => item !== kept && item[field.name] === kept.id)) {
            const rule = `${other.name}_${field.name}_ref`;
            refuse(409, "23503", `update or delete on table "${entity.name}" violates foreign key constraint "${rule}"`);
          }
        }
      }
      tables[entity.name] = rowsOf(entity).filter((item) => item !== kept);
      changed(tables);
    },
  };
}
