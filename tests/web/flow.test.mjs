// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { memorySource } = await import(`${WEB}model/js/services/memory.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);
const { Flow } = await import(`${WEB}model/js/utils/flow.js`);
const { today } = await import(`${WEB}model/js/utils/moments.js`);

const FLOWS = JSON.parse(readFileSync(new URL("../flows.json", import.meta.url), "utf8"));
const CROWD = Object.entries(FLOWS.people).map(([id, { name, unit, roles }]) => ({ id, full_name: name, unit, roles }));
const ASKED = { words: [], filters: [], sort: [], page: 1, size: 20 };

function office() {
  const tables = {};
  const rows = {};
  const told = [];

  function as(id) {
    const person = CROWD.find((item) => item.id === id);
    const model = new Model(DESCRIBED.flow, { sub: id, preferred_username: person.full_name, unit: person.unit, realm_access: { roles: person.roles } });
    return { model, entity: model.entity("phieu"), source: memorySource(model, tables, () => {}, CROWD) };
  }
  const nameOf = (id) => Object.keys(rows).find((name) => rows[name] === id);
  const kept = (name) => tables.phieu.find((row) => row.id === rows[name]);

  async function perform(step) {
    const { model, entity, source } = as(step.as);
    const row = () => source.rowOf(model, entity, rows[step.row]);
    if (step.add) {
      rows[step.row] = tables.phieu?.length ? Math.max(...tables.phieu.map((item) => item.id)) + 1 : 1;
      await source.createRow(entity, step.add);
    } else if (step.act) {
      const { state } = await source.act(entity, await row(), step.act, { note: step.note ?? null, data: step.data ?? null });
      assert.equal(state, step.state);
      Object.entries(step.values ?? {}).forEach(([name, value]) => assert.equal(kept(step.row)[name] ?? null, value, name));
    } else if (step.change) {
      const before = structuredClone(kept(step.row));
      const work = source.updateRow(entity, before, step.change);
      await (step.kept ? assert.rejects(work) : work);
      assert.deepEqual(Object.keys(step.change).map((name) => kept(step.row)[name]), Object.entries(step.change).map(([name, value]) => (step.kept ? before[name] : value)));
    } else if (step.turns) {
      const found = await source.turnsOf(entity, rows[step.turns]);
      assert.deepEqual([found.actions.map((item) => item.name), found.waiting], [step.actions, step.waiting]);
      if (step.votes) {
        assert.deepEqual(found.votes.map((vote) => [vote.done.length, vote.needed]), [step.votes]);
      }
    } else if (step.steps) {
      const found = await source.stepsOf(entity, rows[step.steps]);
      assert.deepEqual(found.map((item) => item.title), step.titles);
      assert.deepEqual(found.map((item) => item.on_behalf), step.behalf ?? step.titles.map(() => null));
    } else if (step.drop) {
      await source.deleteRow(entity, structuredClone(kept(step.drop)));
    } else if (step.restore) {
      await source.restoreRow(entity, { item: rows[step.restore] });
    } else if (step.gone) {
      const { rows: found } = await source.deletedRows(entity, 1, 20);
      assert.deepEqual(found.map((row) => nameOf(row.item)), step.gone);
    } else if (step.pass) {
      await source.pass(entity, await row(), step.pass, null);
    } else if (step.delegate) {
      await source.addDelegation({ receiver: step.delegate, from_day: today(), to_day: today(), note: null });
    } else {
      const { rows: found } = await source.listRows(model, entity, { ...ASKED, waiting: Boolean(step.waits) });
      assert.deepEqual(found.map((item) => nameOf(item.id)).sort(), [...(step.waits ?? step.sees)].sort());
    }
  }
  return { perform, told, as };
}

for (const { title, steps } of FLOWS.cases) {
  test(`quy trình: ${title}`, async () => {
    const { perform } = office();
    for (const [index, step] of steps.entries()) {
      const place = `bước ${index + 1}: ${JSON.stringify(step)}`;
      if (step.refused === "PT404") {
        await assert.rejects(perform(step), /Không tìm thấy dữ liệu (đã xóa )?này/, place);
      } else if (step.refused) {
        await assert.rejects(perform(step), (error) => assert.equal(error.data?.code, step.refused, `${place} ${error.message}`) ?? true);
      } else {
        await perform(step).catch((error) => assert.fail(`${place}\n${error.message}`));
      }
    }
  });
}

test("thanh các bước đi theo quá trình xử lý và điều kiện của dòng", () => {
  const flow = new Flow(DESCRIBED.flow.entities[0].workflow);
  const reader = (money) => ({ me: "x", kindOf: (name) => (name === "so_tien" ? "number" : "people"), valueOf: (name) => (name === "so_tien" ? money : null) });
  const line = (steps, current, money = 1) => flow.line(steps.map((to_state) => ({ to_state })), current, reader(money)).map(({ state, done, current: here }) => `${state.name}${done ? "+" : here ? "*" : ""}`);

  assert.deepEqual(line([], "soan"), ["soan*", "cho_phong", "da_duyet"]);
  assert.deepEqual(line(["cho_phong"], "cho_phong", 9_000_000), ["soan+", "cho_phong*", "cho_giam_doc", "da_duyet"]);
  assert.deepEqual(line(["cho_phong", "soan", "cho_phong"], "cho_phong"), ["soan+", "cho_phong*", "da_duyet"]);
  assert.deepEqual(line(["cho_phong", "tu_choi"], "tu_choi"), ["soan+", "cho_phong+", "tu_choi*"]);
});

test("người được nhắc và người tạo dòng nhận thông báo, trao đổi chỉ người viết xóa được", async () => {
  const { as, perform } = office();
  await perform({ as: "anh", add: { noi_dung: "Mua giấy", so_tien: 1 }, row: "a" });
  await perform({ as: "anh", act: "gui", row: "a", state: "cho_phong" });
  const head = as("bao");
  await head.source.addComment(head.entity, 1, { body: "Nhờ xem giúp", mentions: ["dat"], files: [] });

  assert.deepEqual((await as("anh").source.noticesOf(9)).map((notice) => notice.title), ["Đỗ Gia Bảo trao đổi ở dữ liệu của bạn"]);
  assert.deepEqual((await as("dat").source.noticesOf(9)).map((notice) => notice.title), ["Đỗ Gia Bảo nhắc tới bạn trong một trao đổi"]);
  assert.deepEqual((await head.source.noticesOf(9)).map((notice) => notice.title), ["Mua giấy đang chờ bạn xử lý"]);
  assert.deepEqual((await as("anh").source.commentsOf(as("anh").entity, 1)).map((comment) => comment.mine), [false]);
});
