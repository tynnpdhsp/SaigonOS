// SPDX-License-Identifier: Apache-2.0
import { ApiError } from "../../../shared/js/services/api.js";
import { plain } from "../../../shared/js/utils/names.js";
import { alias, kindOf, WHOLE } from "../utils/model.js";
import { ledger } from "../utils/ledger.js";

const LOST = "Không tìm thấy dữ liệu này.";
const SEARCHED = new Set(["text", "code"]);
const words = new Intl.Collator("vi", { numeric: false, sensitivity: "variant" });

function refuse(status, code, message) {
  throw new ApiError(status, message, { code, message });
}

function compare(first, second) {
  return typeof first === "string" ? words.compare(first, second) : Number(first) - Number(second);
}

export function memorySource(model, tables, changed) {
  const rowsOf = (entity) => (tables[entity.name] ??= []);
  const book = ledger(model, tables, refuse);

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

  const visible = (entity) =>
    rowsOf(entity)
      .map((row) => seen(entity, row))
      .filter((row) => entity.can("read", row));

  function matches(entity, row, typed) {
    const texts = entity.fields.filter((field) => SEARCHED.has(field.type)).map((field) => row[field.name] ?? "");
    const text = plain(texts.join(" "));
    return typed.every((word) => text.includes(plain(word)));
  }

  function filtered(entity, row, [name, value]) {
    return kindOf(entity.field(name)) === "list" ? (row[name] ?? []).includes(value) : String(row[name]) === value;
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

  function own(entity, right, id) {
    const row = rowsOf(entity).find((item) => item.id === Number(id));
    if (!row || !entity.can(right, seen(entity, row))) {
      throw new Error(LOST);
    }
    return row;
  }

  function save(work) {
    const result = book.save(work);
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
    async listRows(_, entity, { words: typed, filters, sort, page, size }) {
      const found = visible(entity).filter((row) => matches(entity, row, typed) && filters.every((filter) => filtered(entity, row, filter)));
      const from = (page - 1) * size;
      return { rows: sorted(entity, found, sort).slice(from, from + size), total: found.length };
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
