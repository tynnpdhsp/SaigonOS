// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { limitQuery, orderOf } = await import(`${WEB}model/js/services/remote.js`);
const { memorySource } = await import(`${WEB}model/js/services/memory.js`);
const { titleOn } = await import(`${WEB}model/js/utils/cells.js`);
const { askedIn, pathFor } = await import(`${WEB}model/js/utils/asked.js`);
const { pattern } = await import(`${WEB}model/js/utils/text.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);

const CASES = JSON.parse(readFileSync(new URL("../screens.json", import.meta.url), "utf8"));
const CROWD = Object.entries(CASES.people).map(([id, { name, unit, role }]) => ({ id: `@${id}`, full_name: name, unit, roles: [role] }));

function desk(id = "@ha", tables = {}) {
  const person = CROWD.find((item) => item.id === id);
  const model = new Model(DESCRIBED.records, { sub: id, preferred_username: person.full_name, unit: person.unit, realm_access: { roles: person.roles } });
  return { model, entity: model.entity("ho_so"), source: memorySource(model, tables, () => {}, CROWD), tables };
}

async function filled() {
  const office = desk();
  for (const ten of CASES.places) {
    await office.source.createRow(office.model.entity("noi_gui"), { ten });
  }
  for (const row of CASES.rows) {
    await office.source.createRow(office.entity, { ...row, nguoi: row.nguoi ? `@${row.nguoi}` : null });
  }
  return office;
}

const office = await filled();
const ASKED = { words: [], filters: [], sort: [], page: 1, size: 20 };
const ids = async (asked) => (await office.source.listRows(office.model, office.entity, { ...ASKED, ...asked })).rows.map((row) => row.id);

test("every filter finds the same rows in the preview as in the database", async () => {
  for (const { where, words = [], found, query } of CASES.filters) {
    assert.deepEqual(await ids({ filters: where, words }), found, query);
  }
});

test("filters become the queries that the database test sends", () => {
  for (const { where, words = [], query } of CASES.filters) {
    const parts = [...words.map((word) => ["search_text", `ilike.${pattern(word)}`]), ...where.map((filter) => limitQuery(office.entity, filter))];
    assert.equal(parts.map((part) => part.join("=")).join("&"), query);
  }
});

test("a table without screens of its own opens its only list", () => {
  const plain = office.model.entity("noi_gui");
  const asked = askedIn(plain, new URLSearchParams());
  assert.equal(plain.views.length, 0);
  assert.equal(asked.screen, plain.screens[0]);
  assert.equal(pathFor(plain, asked), plain.path());
});

test("rows are sorted by several fields", async () => {
  for (const { sort, order, found } of CASES.sorts) {
    assert.equal(orderOf(office.model, office.entity, sort), order);
    assert.deepEqual(await ids({ sort }), found, order);
  }
});

const byKey = (rows) => rows.map((row) => JSON.stringify(row)).sort();

test("figures are the same in the preview as in the database", async () => {
  for (const { ask, found } of CASES.figures) {
    const rows = await office.source.figures(office.entity, { words: [], filters: [], by: [], take: [{ take: "count" }], ...ask });
    assert.deepEqual(byKey(rows), byKey(found), JSON.stringify(ask));
  }
});

test("figures count only the rows that the person may see", async () => {
  const { source, entity } = desk("@dat", office.tables);
  assert.deepEqual(await source.figures(entity, { words: [], filters: [], by: [], take: [{ take: "count" }] }), [[2]]);
});

test("a screen is shown to its roles, an app without screens has one list", () => {
  assert.deepEqual(office.entity.screens.map((view) => view.name), ["dang_mo", "bang", "lich", "anh", "bao_cao"]);
  assert.deepEqual(desk("@dat", {}).entity.screens.map((view) => view.name), ["dang_mo", "bang", "lich", "anh"]);
  assert.deepEqual(office.model.entity("noi_gui").screens.map((view) => [view.name, view.kind, view.title]), [["", "list", "Nơi gửi"]]);
});

test("a calendar names rows by the field it chose, or by the row when that field is empty", async () => {
  const { model, entity, source } = office;
  const { rows } = await source.listRows(model, entity, { ...ASKED, size: 100 });
  const [calendar, board] = [entity.screen("lich"), entity.screen("bang")];
  const [given, empty] = [rows.find((row) => row.nguoi), rows.find((row) => !row.nguoi)];
  assert.equal(titleOn(model, entity, calendar, given), given.nguoi_name);
  assert.equal(titleOn(model, entity, calendar, empty), entity.nameOf(empty));
  assert.equal(titleOn(model, entity, board, given), entity.nameOf(given));
});
