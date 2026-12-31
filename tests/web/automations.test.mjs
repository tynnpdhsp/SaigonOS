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
  const real = (value) => (Array.isArray(value) ? value.map(real) : String(value).startsWith("@") ? ids[value.slice(1)] : value);
  const named = (values) => Object.fromEntries(Object.entries(values).map(([name, value]) => [name, real(value)]));
  const kept = (name) => tables[places[name]].find((row) => row.id === ids[name]);
  const holds = (row, wanted) => Object.entries(named(wanted)).forEach(([name, value]) => assert.deepEqual(row[name] ?? null, value, name));

  async function perform(step) {
    if (step.add) {
      const { model, source } = as(step.as);
      ids[step.row] = await source.createRow(model.entity(step.add), named(step.values));
      places[step.row] = step.add;
    } else if (step.change) {
      const { model, source } = as(step.as);
      await source.updateRow(model.entity(places[step.row]), structuredClone(kept(step.row)), named(step.change));
    } else if (step.drop) {
      const { model, source } = as(step.as);
      await source.deleteRow(model.entity(places[step.drop]), structuredClone(kept(step.drop)));
    } else if (step.restore) {
      const { model, source } = as(step.as);
      await source.restoreRow(model.entity(places[step.restore]), { item: ids[step.restore] });
    } else if (step.gone) {
      const { model, source } = as(step.as);
      const { rows } = await source.deletedRows(model.entity(step.gone), 1, 20);
      assert.deepEqual(rows.map((row) => row.item).sort(), step.rows.map((name) => ids[name]).sort());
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

test("dòng chọn nhiều đồ dùng đọc được tên và lọc được theo từng đồ dùng", async () => {
  const { perform, as } = shop();
  const [linked] = LOANS.cases.filter(({ title }) => title.startsWith("một biên bản liên kết nhiều"));
  for (const step of linked.steps.slice(0, 4)) {
    await perform(step);
  }
  const { model, source } = as("kho");
  const papers = model.entity("bien_ban");
  const asked = (id) => source.listRows(model, papers, { words: [], filters: [["cac_do", "eq", id]], sort: [], page: 1, size: 20 });

  const { rows } = await asked("2");
  assert.deepEqual(rows[0].cac_doRow.map((row) => row.ten), ["Loa, míc", "Máy ảnh"]);
  assert.equal((await asked("3")).total, 0);
  assert.deepEqual(model.links(model.entity("do_dung")).map(({ entity, field }) => `${entity.name}.${field.name}`), ["phieu.do_dung", "bien_ban.cac_do"]);
});

for (const { title, steps } of LOANS.cases) {
  test(`tự động hóa: ${title}`, async () => {
    const { perform } = shop();
    for (const [index, step] of steps.entries()) {
      const done = step.refused ? assert.rejects(perform(step), (error) => error.data.code === step.refused) : perform(step);
      await done.catch((error) => assert.fail(`bước ${index + 1}: ${JSON.stringify(step)}\n${error.message}`));
    }
  });
}
