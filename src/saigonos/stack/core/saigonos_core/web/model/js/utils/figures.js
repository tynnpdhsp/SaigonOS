// SPDX-License-Identifier: Apache-2.0
import { allHold } from "./conditions.js";
import { formulaValue, ordered, rounded, tidy } from "./formulas.js";
import { kindOf } from "./model.js";

const toMinute = (value) => Math.floor(Date.parse(value) / 60_000);
const COMPARABLE = {
  datetime: toMinute,
  file: (value) => JSON.stringify(value.map(({ id }) => id)),
  time: (value) => value.slice(0, 5),
  list: (value) => JSON.stringify([...value].sort()),
  people: (value) => JSON.stringify([...value].sort()),
  links: (value) => JSON.stringify([...value].sort()),
};

const linkOf = (path) => path.split(".")[0];

export function same(field, first, second) {
  const [one, two] = [first ?? null, second ?? null];
  const comparable = COMPARABLE[kindOf(field)];
  return one === null || two === null || !comparable ? one === two : comparable(one) === comparable(two);
}

export const changedIn = (entity, names, before, after) =>
  !before || names.map(linkOf).some((name) => !same(entity.field(name), before[name], after[name]));

const maker = ({ person }) => ({ owner: person.id, owner_name: person.name, owner_unit: person.unit });

export function figures(entity, { before = null, values: given, linked, taken }) {
  const known = new Map();
  const values = { ...maker(entity), ...given };

  function valueOf(path) {
    const [name, inside] = path.split(".");
    if (inside) {
      const row = linked(name);
      return row === undefined ? undefined : (row?.[inside] ?? null);
    }
    const field = entity.field(name);
    if (!field) {
      return values[name] ?? null;
    }
    if (!known.has(name)) {
      known.set(name, read(field));
    }
    return known.get(name);
  }

  function read(field) {
    if (field.type === "rollup") {
      return taken(field);
    }
    if (field.type !== "formula") {
      return values[field.name] ?? null;
    }
    const current = Object.fromEntries(field.names.map((name) => [linkOf(name), valueOf(linkOf(name))]));
    if (field.names.some((name) => name.includes(".")) && !changedIn(entity, field.names, before, current)) {
      return before[field.name] ?? null;
    }
    return field.names.some((name) => valueOf(name) === undefined) ? undefined : formulaValue(field, valueOf);
  }

  return { valueOf, kindOf: (path) => entity.kindAt(path), me: entity.person.id };
}

export function shownPart(entity, values, linked) {
  const kept = { ...values };
  const hidden = new Set();
  const row = {
    me: entity.person.id,
    kindOf: (path) => entity.kindAt(path),
    valueOf: (path) => (path.includes(".") ? linked(linkOf(path))?.[path.split(".")[1]] : kept[path]),
  };
  for (const field of entity.fields) {
    if (field.show_when.length > 0 && !allHold(field.show_when, row)) {
      hidden.add(field.name);
      kept[field.name] = null;
    }
  }
  return { hidden, values: kept };
}

export function takenFrom(field, rows) {
  const { take, field: name, where } = field.rollup;
  const found = rows.filter((row) => allHold(where, row));
  if (take === "count") {
    return found.length;
  }
  const values = found.map((row) => row.valueOf(name) ?? null).filter((value) => value !== null);
  if (take === "sum" || take === "avg") {
    const sum = values.reduce((total, value) => tidy(total + value), 0);
    const result = take === "sum" ? sum : values.length > 0 ? sum / values.length : null;
    return field.decimals === undefined ? result : rounded(result, field.decimals);
  }
  const side = take === "min" ? -1 : 1;
  return values.reduce((best, value) => (best === null || side * ordered(field.result, value, best) > 0 ? value : best), null);
}
