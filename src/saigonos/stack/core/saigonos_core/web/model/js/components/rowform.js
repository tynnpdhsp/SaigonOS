// SPDX-License-Identifier: Apache-2.0
import { figures, shownPart } from "../utils/figures.js";
import { alias, isComputed } from "../utils/model.js";
import { today } from "../utils/moments.js";
import { control, result } from "./fields.js";

function chosenIn(entity, field, row) {
  if (!field.entity || row[field.name] === null) {
    return null;
  }
  const found = row[alias(field)] ?? undefined;
  const target = entity.model.entity(field.entity);
  return { id: row[field.name], name: target.fullNameOf(found ?? { id: row[field.name] }), row: found };
}

export function rowForm(entity, { row = null, starts = {}, prefix = "o", taken = () => null } = {}) {
  const controls = new Map();
  const results = new Map();
  for (const field of entity.fields) {
    if (isComputed(field)) {
      results.set(field.name, result(field, prefix));
    } else {
      const linked = row ? chosenIn(entity, field, row) : (starts[field.name] ?? null);
      controls.set(field.name, control(entity, field, row ? (row[field.name] ?? null) : startOf(field), { linked, prefix }));
    }
  }

  const values = () => ({ ...row, ...Object.fromEntries([...controls].map(([name, item]) => [name, item.peek()])) });
  const linked = (name) => controls.get(name)?.linked();

  function refresh() {
    const { hidden, values: kept } = shownPart(entity, values(), linked);
    controls.forEach((item, name) => {
      item.node.hidden = hidden.has(name);
    });
    const found = figures(entity, { before: row, values: kept, linked, taken });
    results.forEach((item, name) => item.show(item.field.type === "code" ? (row?.[name] ?? null) : found.valueOf(name)));
    return found;
  }

  function read() {
    const found = [...controls].map(([name, item]) => [name, item, item.read()]);
    return {
      wrong: found.find(([, , { ok }]) => !ok)?.[1] ?? null,
      values: Object.fromEntries(found.map(([name, , { value }]) => [name, value])),
    };
  }

  const start = row ? null : JSON.stringify(values());
  return {
    id: row?.id ?? null,
    nodeOf: (field) => (controls.get(field.name) ?? results.get(field.name)).node,
    controlOf: (field) => controls.get(field.name),
    untouched: () => start !== null && start === JSON.stringify(values()),
    refresh,
    read,
  };
}

function startOf(field) {
  if (field.default === undefined) {
    return null;
  }
  if (field.type === "date" && field.default === "today") {
    return today();
  }
  return field.type === "datetime" && field.default === "now" ? new Date().toISOString() : field.default;
}
