// SPDX-License-Identifier: Apache-2.0
import { dayText } from "../../../shared/js/utils/days.js";
import { filteredPath } from "../utils/asked.js";
import { isAdded, keysAlong } from "../utils/cross.js";
import { filtersOf, limitsOf } from "../utils/filters.js";
import { tidy } from "../utils/formulas.js";
import { choicesOf, eachOf, limitsFor } from "../utils/groups.js";
import { grouped } from "./figures.js";

const MOST_CATEGORIES = 10;
const MOST_PARTS = 6;
const REST = { key: undefined, title: "Khác", rest: true };

const SHORT = new Set(["day", "week"]);

const add = (values) => {
  const known = values.filter((value) => value !== null);
  return known.length > 0 ? known.reduce((sum, value) => tidy(sum + value), 0) : null;
};

// Giữ các mục lớn nhất theo thứ tự cũ, gộp phần còn lại vào mục Khác nếu cộng được
function largest(items, weight, most, added) {
  if (items.length <= most) {
    return { kept: items, rest: [] };
  }
  const top = new Set(items.toSorted((first, second) => (weight(second) ?? 0) - (weight(first) ?? 0)).slice(0, added ? most - 1 : most));
  return { kept: items.filter((item) => top.has(item)), rest: added ? items.filter((item) => !top.has(item)) : [] };
}

export async function chartData(model, entity, { by, split, take, field, where, chart }, signal) {
  const limits = limitsOf(entity, where);
  const { groups, names } = await grouped(model, entity, { filters: filtersOf(entity, limits), by: [by, split].filter(Boolean), take: [{ take, field }] }, signal);
  const known = groups.filter(({ values }) => values[0] !== null);
  const cells = new Map(known.map(({ keys, values }) => [JSON.stringify(keys), values[0]]));
  const at = (category, part) => cells.get(JSON.stringify(split ? [category, part] : [category])) ?? null;
  const timed = Boolean(eachOf(entity, by));
  const added = isAdded(take);
  const every = keysAlong(entity, by, known.map(({ keys }) => keys[0]), names[0]);
  const all = timed && chart === "line" ? every.filter(({ key }) => key !== null) : every;
  const parts = split ? keysAlong(entity, split, known.map(({ keys }) => keys[1]), names[1]) : [{ key: undefined, title: null }];
  const total = (category) => add(parts.map((part) => at(category.key, part.key)));
  const ranked = timed || choicesOf(entity.shown(by.field)) ? all : all.toSorted((first, second) => (total(second) ?? 0) - (total(first) ?? 0));
  const { kept: categories, rest } = timed ? { kept: all, rest: [] } : largest(ranked, total, chart === "pie" ? MOST_PARTS : MOST_CATEGORIES, added);
  const { kept: series, rest: others } = largest(parts, (part) => add(all.map((category) => at(category.key, part.key))), MOST_PARTS, added);
  const place = (part) => (split && choicesOf(entity.shown(split.field)) && parts.length <= MOST_PARTS ? choicesOf(entity.shown(split.field)).findIndex((choice) => choice.value === part.key) : series.indexOf(part));
  const valuesOf = (partKeys, categoryKeys) => add(categoryKeys.flatMap((category) => partKeys.map((part) => at(category, part))));
  const rows = [...categories.map((item) => ({ ...item, keys: [item.key] })), ...(rest.length > 0 ? [{ ...REST, keys: rest.map((item) => item.key) }] : [])];
  const columns = [...series.map((item) => ({ ...item, slot: item.key === null ? null : place(item) % MOST_PARTS, keys: [item.key] })), ...(others.length > 0 ? [{ ...REST, keys: others.map((item) => item.key) }] : [])];
  return {
    timed,
    added,
    split: Boolean(split),
    categories: rows.map(({ key, title, rest: folded }) => ({ key, title, short: key && SHORT.has(eachOf(entity, by)) ? dayText(key).slice(0, 5) : title, rest: Boolean(folded) })),
    series: columns.map((column) => ({ title: column.title, slot: column.slot ?? null, key: column.key, rest: Boolean(column.rest), values: rows.map((row) => valuesOf(column.keys, row.keys)) })),
    path: (category, part = null) =>
      category.rest || part?.rest ? null : filteredPath(entity, [...limits, ...limitsFor(entity, by, category.key), ...(split && part ? limitsFor(entity, split, part.key) : [])]),
  };
}
