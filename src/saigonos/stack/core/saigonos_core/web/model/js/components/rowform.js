// SPDX-License-Identifier: Apache-2.0
import { figures, shownPart } from "../utils/figures.js";
import { alias, isComputed, nameOf } from "../utils/model.js";
import { defaultOf } from "../utils/moments.js";
import { control, fixed, result, unseen } from "./fields.js";

const ONCE = "Sau khi lưu, bạn không xem lại được trường này.";

export function chosenIn(entity, field, row) {
  if ((row[field.name] ?? null) === null || (!field.entity && field.type !== "person")) {
    return null;
  }
  if (field.type === "person") {
    const [id, name] = [row[field.name], row[nameOf(field)]];
    if (field.many) {
      const names = name?.split(", ") ?? [];
      return id.map((person, index) => ({ id: person, name: names[index] ?? "Không rõ" }));
    }
    return { id, name, row: { id, full_name: name } };
  }
  const target = entity.model.entity(field.entity);
  const rows = [row[alias(field)] ?? []].flat();
  const chosen = [row[field.name]].flat().map((id) => {
    const found = rows.find((item) => item.id === id);
    return { id, name: target.fullNameOf(found ?? { id }), row: found };
  });
  return field.many ? chosen : chosen[0];
}

export function rowForm(entity, { row = null, starts = {}, given = {}, prefix = "o", taken = () => null } = {}) {
  const controls = new Map();
  const results = new Map();
  const kept = new Map();
  const { person } = entity;
  const mine = entity.fields.filter((field) => field.type === "person" && field.default === "me").map((field) => [nameOf(field), person.name]);
  const started = row ?? Object.fromEntries([...entity.fields.map((field) => [field.name, isComputed(field) ? null : (given[field.name] ?? defaultOf(field, person))]), ...mine]);
  for (const field of entity.fields) {
    const seen = entity.sees(field);
    if (isComputed(field)) {
      results.set(field.name, result(field, prefix));
    } else if (row && !seen) {
      kept.set(field.name, unseen(field));
    } else if (!entity.edits(field)) {
      kept.set(field.name, fixed(entity, field, started));
    } else {
      const linked = row || field.type === "person" ? chosenIn(entity, field, started) : (starts[field.name] ?? null);
      controls.set(field.name, control(entity, field, started[field.name] ?? null, { linked, prefix, note: seen ? null : ONCE }));
    }
  }

  const named = ([name, item]) => (item.field.type === "person" ? [[`${name}_name`, item.linked()?.full_name ?? null]] : []);
  const values = () => ({ ...started, ...Object.fromEntries([...controls].flatMap(([name, item]) => [[name, item.peek()], ...named([name, item])])) });
  const linked = (name) => controls.get(name)?.linked();

  function refresh() {
    const { hidden, values: seen } = shownPart(entity, values(), linked);
    controls.forEach((item, name) => {
      item.node.hidden = hidden.has(name);
    });
    kept.forEach((node, name) => {
      node.hidden = hidden.has(name);
    });
    const found = figures(entity, { before: row, values: seen, linked, taken });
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
    nodeOf: (field) => kept.get(field.name) ?? (controls.get(field.name) ?? results.get(field.name)).node,
    controlOf: (field) => controls.get(field.name),
    untouched: () => start !== null && start === JSON.stringify(values()),
    refresh,
    read,
  };
}
