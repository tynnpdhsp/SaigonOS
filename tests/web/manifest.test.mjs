// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import { WEB } from "./env.mjs";

const { freeName } = await import(`${WEB}shared/js/utils/names.js`);
const edit = await import(`${WEB}console/js/model/manifest.js`);

const EXAMPLE = JSON.parse(readFileSync(new URL("../../examples/thiet-bi/saigonos-app.json", import.meta.url), "utf8"));
const FIELD = { length: 26, fallback: "truong" };
let app;
let fresh;

beforeEach(() => {
  app = structuredClone(EXAMPLE);
  fresh = new edit.Published(null);
});

test("tên kỹ thuật lấy từ tên tiếng Việt, không trùng và không quá dài", () => {
  assert.equal(freeName("Đơn vị tính", FIELD), "don_vi_tinh");
  assert.equal(freeName("5S & an toàn", FIELD), "truong_5s_an_toan");
  assert.equal(freeName("", FIELD), "truong");
  assert.equal(freeName("Ngày bắt đầu thực hiện nhiệm vụ", FIELD), "ngay_bat_dau_thuc_hien");
  assert.equal(freeName("Tên", { ...FIELD, taken: ["ten", "ten_2"] }), "ten_3");
  assert.equal(freeName("Ngày bắt đầu thực hiện nhiệm", { ...FIELD, taken: ["ngay_bat_dau_thuc_hien"] }), "ngay_bat_dau_thuc_hien_2");
  assert.equal(freeName("Trưởng phòng", { length: 31, fallback: "vai-tro", mark: "-" }), "truong-phong");
});

test("bảng chưa phát hành đổi tên thì các liên kết đi theo", () => {
  const room = app.entities[1];

  edit.retitleEntity(app, fresh, room, "Phòng ban");

  assert.equal(room.name, "phong_ban");
  assert.equal(app.entities[0].fields.find((field) => field.name === "phong").entity, "phong_ban");
});

test("bảng, trường và vai trò đã phát hành giữ tên kỹ thuật", () => {
  const live = new edit.Published({ version: "1.0.0", manifest: structuredClone(app), hidden: { entities: [], fields: {} } });
  const [thing] = app.entities;

  edit.retitleEntity(app, live, thing, "Tài sản");
  edit.retitleField(app, thing, live, thing.fields[1], "Tên tài sản");
  edit.describeRole(app, live, app.roles[0], "Người quản lý");

  assert.deepEqual([thing.name, thing.fields[1].name, app.roles[0].name], ["thiet_bi", "ten", "thiet-bi.quan-ly"]);
  assert.deepEqual([thing.title, thing.fields[1].title, app.roles[0].description], ["Tài sản", "Tên tài sản", "Người quản lý"]);
});

test("tên của phần đã bỏ không được dùng lại cho phần mới", () => {
  const old = structuredClone(app);
  const note = { name: "bao_hanh", title: "Bảo hành" };
  const live = new edit.Published({ version: "1.0.0", manifest: old, hidden: { entities: [{ name: "kho", title: "Kho", fields: [] }], fields: { thiet_bi: [note] } } });
  const [thing] = app.entities;
  edit.dropField(thing, thing.fields.at(-1));

  assert.deepEqual(live.droppedFields(thing).map((field) => field.name), ["ghi_chu", "bao_hanh"]);
  assert.equal(edit.fieldName(thing, live, "Ghi chú"), "ghi_chu_2");
  assert.equal(edit.entityName(app, live, "Kho"), "kho_2");
});

test("xóa bảng thì bỏ luôn các trường liên kết tới nó", () => {
  const [, room] = app.entities;
  assert.deepEqual(edit.linksTo(app, room).map((entity) => entity.name), ["thiet_bi"]);

  edit.dropEntity(app, room);

  assert.deepEqual(app.entities.map((entity) => entity.name), ["thiet_bi", "bao_hong"]);
  assert.ok(!app.entities[0].fields.some((field) => field.entity));
});

test("đổi kiểu bỏ các tùy chọn không còn hợp", () => {
  const field = { name: "ma", title: "Mã", required: true, unique: true, max_length: 20, hint: "Mã dán trên thiết bị.", default: "a" };
  const entity = { label: "ma", fields: [field] };

  edit.retypeField(app, entity, field, "boolean");

  assert.deepEqual(field, { name: "ma", title: "Mã", type: "boolean", required: true, default: false, hint: "Mã dán trên thiết bị." });
  assert.ok(!("label" in entity));
});

test("lựa chọn mặc định đi theo khi đổi chữ và mất khi xóa", () => {
  const field = { choices: [], default: null };
  const good = edit.addChoice(field, "Tốt");
  field.default = good.value;

  edit.retitleChoice(field, good, "Rất tốt");
  assert.deepEqual([good.value, field.default], ["rat_tot", "rat_tot"]);
  edit.dropChoice(field, good);
  assert.deepEqual(field, { choices: [] });
});

test("mức quyền đọc từ luật và ghi lại thành luật gọn", () => {
  const [thing, , report] = app.entities;
  const [manager, staff] = app.roles.map((role) => role.name);
  const level = (entity, role) => edit.levelOf(edit.rightsOf(entity, role));

  assert.deepEqual([level(thing, manager), level(thing, staff)], ["all", "read"]);
  assert.equal(level(report, staff), "custom");
  edit.giveRights(app, report, staff, edit.LEVELS.find((item) => item.level === "own").rights);
  assert.deepEqual(report.access, [
    { roles: [manager], allow: ["read", "create", "update", "delete"] },
    { roles: [staff], allow: ["read", "create", "update", "delete"], own: true },
  ]);
  edit.giveRights(app, thing, staff, edit.LEVELS.find((item) => item.level === "all").rights);
  assert.deepEqual(thing.access, [{ roles: [manager, staff], allow: ["read", "create", "update", "delete"] }]);
  for (const { rights, level: name } of edit.LEVELS) {
    edit.giveRights(app, thing, staff, rights);
    assert.equal(level(thing, staff), name);
  }
});

test("xóa vai trò bỏ vai trò khỏi mọi luật", () => {
  edit.dropRole(app, app.roles[1]);

  assert.ok(app.entities.every((entity) => entity.access.length === 1 && entity.access[0].roles.length === 1));
});

test("so hai bản không tính số phiên bản và thứ tự khóa", () => {
  const { name, title, ...rest } = structuredClone(app);

  assert.ok(edit.sameApp(app, { ...rest, version: "9.0.0", title, name }));
  assert.ok(!edit.sameApp(app, { ...app, title: "Khác" }));
  assert.ok(!edit.sameApp(app, null));
});
