// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { memorySource } = await import(`${WEB}model/js/services/memory.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);

const LOANS = JSON.parse(readFileSync(new URL("../automations.json", import.meta.url), "utf8"));
const CROWD = Object.entries(LOANS.people).map(([id, { name, unit, roles }]) => ({ id, full_name: name, unit, roles }));

function shop() {
  const tables = {};
  const ids = {};
  const places = {};

  const as = (id) => {
    const person = CROWD.find((item) => item.id === id);
    const model = new Model(DESCRIBED.loans, { sub: id, preferred_username: person.full_name, unit: person.unit, realm_access: { roles: person.roles } });
    return { model, source: memorySource(model, tables, () => {}, CROWD) };
  };
  const named = (values) => Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value).startsWith("@") ? ids[value.slice(1)] : value]));
  const kept = (name) => tables[places[name]].find((row) => row.id === ids[name]);
  const holds = (row, wanted) => Object.entries(named(wanted)).forEach(([name, value]) => assert.equal(row[name] ?? null, value, name));

  async function perform(step) {
    if (step.add) {
      const { model, source } = as(step.as);
      ids[step.row] = await source.createRow(model.entity(step.add), named(step.values));
      places[step.row] = step.add;
    } else if (step.change) {
      const { model, source } = as(step.as);
      await source.updateRow(model.entity(places[step.row]), structuredClone(kept(step.row)), step.change);
    } else if (step.act) {
      const { model, source } = as(step.as);
      const entity = model.entity(places[step.row]);
      await source.act(entity, await source.rowOf(model, entity, ids[step.row]), step.act, { note: null, data: null });
    } else if (step.has) {
      holds(kept(step.row), step.has);
    } else if (step.count) {
      const rows = tables[step.count] ?? [];
      assert.equal(rows.length, step.is);
      holds(rows.at(-1) ?? {}, step.last ?? {});
    } else {
      const found = (await as(step.told).source.noticesOf(50)).find((notice) => notice.title === step.title);
      assert.equal(Boolean(found), !step.none, step.title);
      if (step.body) {
        assert.equal(found.body.replaceAll("\u00a0", " "), step.body);
      }
    }
  }
  return { perform, as };
}

for (const { title, steps } of LOANS.cases) {
  test(`tự động hóa: ${title}`, async () => {
    const { perform } = shop();
    for (const [index, step] of steps.entries()) {
      await perform(step).catch((error) => assert.fail(`bước ${index + 1}: ${JSON.stringify(step)}\n${error.message}`));
    }
  });
}
