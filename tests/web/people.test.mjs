// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { memorySource } = await import(`${WEB}model/js/services/memory.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);
const { explained } = await import(`${WEB}shared/js/utils/errors.js`);
const { castOf, sampleTables } = await import(`${WEB}model/js/utils/samples.js`);

const ASKED = { words: [], filters: [], sort: null, page: 1, size: 20 };
const [STAFF, HEAD, HR] = ["nhan-vien", "truong-phong", "nhan-su"].map((name) => `don-nghi.${name}`);
const CROWD = castOf([STAFF, HEAD, HR]);
const [{ full_name: MY_NAME, ...MINE }, NEAR, , , , , OTHER] = CROWD;
const ME = { ...MINE, name: MY_NAME };
let tables;

function as(role, person = ME) {
  const model = new Model(DESCRIBED.leave, { sub: person.id, preferred_username: person.name ?? person.full_name, unit: person.unit, realm_access: { roles: [role] } });
  return { model, leaves: model.entity("don"), days: model.entity("phep_nam"), source: memorySource(model, tables, () => {}, CROWD) };
}

const leave = (changes = {}) => ({ ly_do: "Về quê", tu_ngay: "2027-01-11", den_ngay: "2027-01-12", nguoi_duyet: NEAR.id, da_duyet: false, ...changes });
const refusal = ({ model, leaves }, work) =>
  work.then(
    () => null,
    (error) => explained(error, model, leaves).text,
  );

beforeEach(() => {
  tables = {};
});

test("người được chọn hiện bằng họ tên, tìm được không dấu", async () => {
  const { leaves, source, model } = as(STAFF);
  const id = await source.createRow(leaves, leave({ ban_giao: OTHER.id }));

  const row = await source.rowOf(model, leaves, id);
  assert.deepEqual([row.ban_giao_name, row.owner_name, row.so_ngay, row.nam], [OTHER.full_name, ME.name, 2, 2027]);
  assert.equal(row.tom_tat, `${ME.name} nghỉ từ 11/01/2027, ${NEAR.full_name} duyệt`);
  assert.deepEqual((await source.people(leaves, leaves.field("ban_giao"), "khanh linh", null, 20)).map((person) => person.id), [OTHER.id]);
  assert.ok(!(await source.people(leaves, leaves.field("nguoi_duyet"), "", null, 20)).some((person) => person.id === ME.id));
});

test("trưởng phòng chỉ thấy đơn của người cùng đơn vị", async () => {
  await as(STAFF).source.createRow(as(STAFF).leaves, leave());
  await as(STAFF, OTHER).source.createRow(as(STAFF, OTHER).leaves, leave({ ly_do: "Khám bệnh" }));
  assert.notEqual(OTHER.unit, ME.unit);

  const { model, leaves, source } = as(HEAD);
  assert.deepEqual((await source.listRows(model, leaves, ASKED)).rows.map((row) => row.owner), [ME.id]);
  assert.deepEqual([leaves.can("update", tables.don[0]), leaves.can("update", tables.don[1]), leaves.can("delete", tables.don[0])], [true, false, false]);
  assert.deepEqual([as(STAFF).leaves, leaves].map((entity) => entity.edits(entity.field("da_duyet"))), [false, true]);
});

test("người nhận bàn giao xem được đơn mà không sửa được", async () => {
  await as(STAFF).source.createRow(as(STAFF).leaves, leave({ ban_giao: OTHER.id }));

  const { model, leaves, source } = as(STAFF, OTHER);
  const [row] = (await source.listRows(model, leaves, ASKED)).rows;
  assert.deepEqual([row.ly_do, leaves.can("read", row), leaves.can("update", row)], ["Về quê", true, false]);
});

test("số ngày đã nghỉ tính theo người và theo năm, quá số ngày còn lại thì bị chặn", async () => {
  const hr = as(HR);
  const balance = async (nguoi, nam, duoc_nghi) => hr.source.createRow(hr.days, { nguoi, nam, duoc_nghi });
  await balance(ME.id, 2027, 3);
  await balance(ME.id, 2028, 12);
  await balance(OTHER.id, 2027, 12);
  const { leaves, source } = as(STAFF);
  await source.createRow(leaves, leave());
  const head = as(HEAD);
  const approve = async (id) => head.source.updateRow(head.leaves, await head.source.rowOf(head.model, head.leaves, id), { da_duyet: true });
  await approve(1);

  assert.deepEqual(tables.phep_nam.map((row) => [row.da_nghi, row.con_lai]), [[2, 1], [0, 12], [0, 12]]);
  await as(STAFF).source.createRow(as(STAFF).leaves, leave({ tu_ngay: "2027-02-01", den_ngay: "2027-02-02" }));
  assert.equal(await refusal(head, approve(2)), "Đơn này vượt quá số ngày phép còn lại trong năm.");
  assert.equal(tables.don[1].da_duyet, false);
});

test("quy tắc dùng được người tạo dòng", async () => {
  const staff = as(STAFF);
  await staff.source.createRow(staff.leaves, leave());

  assert.equal(await refusal(staff, staff.source.createRow(staff.leaves, leave({ tu_ngay: "2027-01-12", den_ngay: "2027-01-13" }))), "Bạn đã có đơn nghỉ trong khoảng ngày này.");
  assert.equal(await refusal(staff, staff.source.createRow(staff.leaves, leave({ tu_ngay: "2027-03-01", den_ngay: "2027-03-01", nguoi_duyet: ME.id }))), "Người duyệt phải khác người làm đơn.");
  const other = as(STAFF, OTHER);
  assert.equal(await refusal(other, other.source.createRow(other.leaves, leave())), null);
});

test("lịch sử ghi ai sửa trường nào, file giữ tên và dung lượng", async () => {
  const { model, leaves, source } = as(STAFF);
  const file = await source.uploadFile({ name: "giay-kham.pdf", type: "application/pdf", size: 2048 });
  const id = await source.createRow(leaves, leave({ giay_to: [file] }));
  await source.updateRow(leaves, await source.rowOf(model, leaves, id), { ly_do: "Khám sức khỏe" });

  const [change, added] = await source.historyOf(leaves, id);
  assert.deepEqual([change.operation, change.actor, change.changes], ["UPDATE", ME.name, { ly_do: ["Về quê", "Khám sức khỏe"] }]);
  assert.equal(added.operation, "INSERT");
  assert.deepEqual((await source.rowOf(model, leaves, id)).giay_to, [file]);
  await assert.rejects(source.fileUrl(file), /không có nội dung để mở/);
});

test("nhập nhiều dòng một lần, một dòng sai thì không dòng nào được thêm", async () => {
  const { model, leaves, source } = as(STAFF);
  await source.addRows(leaves, [leave(), leave({ tu_ngay: "2027-05-04", den_ngay: "2027-05-04" })]);
  assert.equal(tables.don.length, 2);

  const bad = source.addRows(leaves, [leave({ tu_ngay: "2027-06-01", den_ngay: "2027-06-01" }), leave()]);
  assert.equal(await refusal({ model, leaves }, bad), "Bạn đã có đơn nghỉ trong khoảng ngày này.");
  assert.equal(tables.don.length, 2);
});

test("dữ liệu mẫu có người duyệt và file", () => {
  const { entities } = new Model(DESCRIBED.leave, { sub: ME.id, preferred_username: "x" });
  const { don: leaves } = sampleTables(entities, {}, Date.now(), CROWD);

  assert.ok(leaves.every((row) => CROWD.some((person) => person.id === row.nguoi_duyet)));
  assert.ok(leaves.some((row) => row.giay_to?.[0].name.includes(".")));
});

test("mỗi vai trò có từ ba người, đơn vị nào cũng có đủ các vai trò", () => {
  for (const count of [1, 2, 3, 4, 5]) {
    const roles = Array.from({ length: count }, (_, index) => `mau.vai-${index}`);
    const cast = castOf(roles);
    assert.ok(roles.every((role) => cast.filter((person) => person.roles.includes(role)).length >= 3));
    const [first] = cast;
    assert.deepEqual(new Set(cast.filter((person) => person.unit === first.unit).flatMap((person) => person.roles)), new Set(roles));
  }
  const many = Array.from({ length: 20 }, (_, index) => `mau.vai-${index}`);
  assert.deepEqual(new Set(castOf(many).flatMap((person) => person.roles)), new Set(many));
});
