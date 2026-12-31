// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { memorySource } = await import(`${WEB}model/js/services/memory.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);
const { explained, said } = await import(`${WEB}shared/js/utils/errors.js`);
const { castOf } = await import(`${WEB}model/js/utils/samples.js`);
const { layoutOf } = await import(`${WEB}model/js/utils/layout.js`);
const { partsIn, targetsOf } = await import(`${WEB}model/js/utils/sheetplan.js`);
const { readFrom } = await import(`${WEB}model/js/services/rows.js`);
const { settingsOf } = await import(`${WEB}model/js/services/settings.js`);

const ASKED = { words: [], filters: [], sort: [], page: 1, size: 20 };
const [CLERK, ACCOUNTANT, MANAGER] = ["van-thu", "ke-toan", "quan-ly"].map((name) => `nhan-su.${name}`);
const CROWD = castOf([CLERK, ACCOUNTANT, MANAGER]);
const [ME] = CROWD;
let tables;

function as(role, data = DESCRIBED.staff) {
  const model = new Model(data, { sub: ME.id, preferred_username: ME.full_name, unit: ME.unit, realm_access: { roles: [role] } });
  const source = memorySource(model, tables, () => {}, CROWD);
  return { model, source, staff: model.entity("nhan_vien"), extra: model.entity("phu_cap"), rooms: model.entity("phong"), wishes: model.entity("de_nghi") };
}

const names = (entity) => entity.fields.map((field) => field.name);
const refusal = async (work) => (await work.then(() => null, (error) => error)).data;
const worker = { ho_ten: "Lê Thị Nhân", luong: 5000, can_cuoc: "079202001234" };

beforeEach(() => {
  tables = {};
});

test("mỗi vai trò chỉ biết các trường mình được xem", () => {
  assert.deepEqual(names(as(CLERK).staff), ["ma", "ho_ten", "phong", "cap_tren"]);
  assert.deepEqual(names(as(MANAGER).staff), ["ma", "ho_ten", "phong", "cap_tren", "can_cuoc", "luong"]);
  assert.deepEqual([names(as(CLERK).rooms), names(as(ACCOUNTANT).rooms)], [["ten"], ["ten", "quy_luong"]]);
  assert.equal(as(CLERK).staff.any("luong").title, "Lương");
});

test("form thêm có cả trường nhập một lần rồi không xem lại được, trừ trường tính sẵn", () => {
  const { staff, extra, model } = as(CLERK);
  const { extra: whole } = as(ACCOUNTANT);

  assert.deepEqual(names(staff.blank), ["ma", "ho_ten", "phong", "cap_tren", "can_cuoc", "luong", "nguoi_ky", "hop_dong"]);
  assert.deepEqual(names(extra.blank), ["loai", "so_tien"]);
  assert.equal(whole.blank, whole);
  assert.ok(staff.blank.can("create") && staff.blank.path() === staff.path());
  const taken = { data: { code: "23505", message: 'violates unique constraint "nhan_vien_can_cuoc_unique"' } };
  assert.equal(explained(taken, model, staff.blank).field.name, "can_cuoc");
});

test("giá trị bị giới hạn không hiện ở danh sách, chi tiết, bộ lọc, số liệu và lịch sử", async () => {
  const { source: clerk, staff, model } = as(CLERK);
  const id = await clerk.createRow(staff, worker, { phu_cap: [{ loai: "Đi lại", so_tien: 70 }] });
  const { source: accountant, staff: every, model: whole } = as(ACCOUNTANT);

  assert.equal((await accountant.rowOf(whole, every, id)).luong, 5000);
  const row = await clerk.rowOf(model, staff, id);
  assert.deepEqual([row.luong, row.can_cuoc, row.thuong, row.nguoi_ky_name], [null, null, null, null]);
  assert.deepEqual((await clerk.linesOf(model, model.entity("phu_cap"), id)).map((line) => line.so_tien), [null]);
  assert.equal((await accountant.linesOf(whole, whole.entity("phu_cap"), id))[0].so_tien, 70);
  const limited = { ...ASKED, filters: [["luong", "gt", 1]] };
  assert.equal((await accountant.listRows(whole, every, limited)).total, 1);
  assert.equal((await clerk.listRows(model, model.full.entity("nhan_vien"), limited)).total, 0);
  const take = [{ take: "count" }, { take: "sum", field: "luong" }];
  assert.deepEqual(await clerk.figures(staff, { ...ASKED, by: [], take }), [[1, null]]);
  assert.deepEqual(await accountant.figures(every, { ...ASKED, by: [], take }), [[1, 5000]]);
  await accountant.patchRow(every, { id }, { luong: 6000 });
  assert.deepEqual((await accountant.historyOf(every, id)).map((item) => item.changes && Object.keys(item.changes)), [["luong", "thuong"], null]);
});

test("lịch sử bỏ lần sửa chỉ gồm trường bị giới hạn", async () => {
  const { source, staff } = as(ACCOUNTANT);
  const id = await as(CLERK).source.createRow(staff, worker, {});
  await source.patchRow(staff, { id }, { luong: 1 });
  await source.patchRow(staff, { id }, { ho_ten: "Đã sửa", luong: 2 });

  const told = memorySource(as(CLERK).model, tables, () => {}, CROWD);
  assert.deepEqual((await told.historyOf(as(CLERK).staff, id)).map((item) => item.operation), ["INSERT"]);
});

test("người không được xem thì không ghi đè được, dòng con đang có vẫn giữ giá trị", async () => {
  const { source, staff, extra, model } = as(CLERK);
  const id = await source.createRow(staff, worker, { phu_cap: [{ loai: "Đi lại", so_tien: 70 }] });
  const [line] = await source.linesOf(model, extra, id);

  const denied = { code: "42501", message: "Vai trò của bạn không được nhập hoặc sửa trường Lương." };
  assert.deepEqual(await refusal(source.patchRow(staff, { id }, { luong: 5000 })), denied);
  await source.updateRow(staff, { id }, { ho_ten: "Đã sửa" }, { phu_cap: [{ loai: "Mới", so_tien: 5 }, { id: line.id, loai: "Xăng xe" }] });

  assert.deepEqual(tables.phu_cap.map((item) => [item.loai, item.so_tien]).sort(), [["Mới", 5], ["Xăng xe", 70]]);
  assert.deepEqual([tables.nhan_vien[0].ho_ten, tables.nhan_vien[0].luong], ["Đã sửa", 5000]);
});

test("nhập Excel không có trường bị giới hạn và bỏ qua bảng con có trường này", async () => {
  const { staff, source, model } = as(CLERK);

  assert.deepEqual(targetsOf(staff).map(({ field, part }) => [part, field.name]), [[null, "ma"], [null, "ho_ten"], [null, "phong"], [null, "cap_tren"]]);
  assert.deepEqual([partsIn(staff).length, partsIn(as(ACCOUNTANT).staff).length], [0, 1]);
  await source.createRow(staff, worker, {});
  const [twin] = await source.importRows(staff, null, [{ key: null, data: { ho_ten: "Trùng", can_cuoc: worker.can_cuoc } }]);
  assert.equal(twin.code, "23505");
  const error = Object.assign(new Error(twin.message), { data: twin });
  assert.equal(said(error, model, staff), "Số căn cước: giá trị này đã được dùng.");
});

test("nút của quy trình điền được trường không được xem lại", async () => {
  const { wishes, source, model } = as(CLERK);
  const id = await source.createRow(wishes, { ly_do: "Đủ hạn", muc_moi: 10 });
  const row = await source.rowOf(model, wishes, id);

  await source.act(wishes, row, "gui", { data: { so_thang: 24, muc_moi: 12 } });

  assert.deepEqual([tables.de_nghi[0].muc_moi, (await source.rowOf(model, wishes, id)).muc_moi], [12, null]);
});

const changed = (change) => {
  const data = structuredClone(DESCRIBED.staff);
  change(Object.fromEntries(data.entities.map((entity) => [entity.name, entity])), data);
  return data;
};
const VIEW = { kind: "list", roles: [], columns: [], where: [], sort: [], totals: [], edit: false };
const BLOCK = { kind: "number", title: "Số", roles: [], table: "nhan_vien", where: [], take: "count", rows: 5 };

test("màn hình, khối trang chủ và mẫu in cần trường bị giới hạn thì không hiện", () => {
  const data = changed(({ nhan_vien: staff }, all) => {
    staff.views = [
      { ...VIEW, name: "tat_ca", title: "Tất cả", columns: ["phong", "luong"], totals: ["luong"], sort: [{ field: "luong", down: true }, { field: "ho_ten", down: false }] },
      { ...VIEW, name: "luong_cao", title: "Lương cao", where: [{ field: "luong", op: ">", value: 9 }] },
      { ...VIEW, name: "bao_cao", title: "Báo cáo", kind: "report", by: { field: "phong" }, take: "sum", field: "luong" },
      { ...VIEW, name: "the", title: "Thẻ", kind: "gallery", label: "can_cuoc", image: "hop_dong" },
      { ...VIEW, name: "lich", title: "Lịch", kind: "calendar", label: "can_cuoc", date: "created_at" },
    ];
    const print = { paper: "portrait", when: [] };
    staff.prints = [
      { ...print, name: "phieu", title: "Phiếu", names: ["ho_ten", "phong.ten"], blocks: [{ kind: "text", columns: [] }] },
      { ...print, name: "phieu_luong", title: "Phiếu lương", names: ["ho_ten", "luong"], blocks: [] },
      { ...print, name: "phu_cap", title: "Phụ cấp", names: [], blocks: [{ kind: "lines", table: "phu_cap", columns: ["loai", "so_tien"] }] },
    ];
    all.home = [BLOCK, { ...BLOCK, take: "sum", field: "luong" }, { ...BLOCK, kind: "list", view: "luong_cao" }, { ...BLOCK, table: "phong", where: [{ field: "quy_luong", op: "filled" }] }, { kind: "text", text: "Chào", roles: [], where: [] }];
  });

  const { staff, model } = as(CLERK, data);
  assert.deepEqual(staff.screens.map((view) => view.name), ["tat_ca", "lich"]);
  const [all, calendar] = staff.screens;
  assert.deepEqual([all.columns, all.totals, all.sort.map(({ field }) => field), calendar.label], [["phong"], [], ["ho_ten"], undefined]);
  assert.deepEqual([staff.prints.map((print) => print.name), model.home.map((block) => block.kind)], [["phieu"], ["number", "text"]]);
  const whole = as(ACCOUNTANT, data);
  assert.deepEqual([whole.staff.screens.length, whole.staff.prints.length, whole.model.home.length], [5, 3, 5]);
});

test("nhóm trên form giữ tên khi trường đầu nhóm bị giới hạn", () => {
  const data = changed(({ nhan_vien: staff }) => {
    const [code, name, room, boss, card, pay] = staff.fields;
    staff.fields = [name, { ...pay, group: "Lương" }, code, { ...card, group: "Giấy tờ" }, { ...room, group: "Tổ chức" }, boss];
  });

  const { groups } = layoutOf(as(CLERK, data).staff);
  assert.deepEqual(groups.map(({ title, fields }) => [title, fields.map((field) => field.name)]), [["Thông tin", ["ho_ten"]], ["Lương", ["ma"]], ["Tổ chức", ["phong", "cap_tren"]]]);
});

test("điều kiện của nút dùng trường bị giới hạn để máy chủ xét", () => {
  const data = changed(({ de_nghi: wish }) => {
    wish.workflow.actions[0].when = [{ field: "muc_moi", op: ">", value: 0 }, { field: "ly_do", op: "filled" }];
  });

  assert.deepEqual(as(CLERK, data).wishes.flow.action("gui").when.map(({ field }) => field), ["ly_do"]);
  assert.equal(as(ACCOUNTANT, data).wishes.flow.action("gui").when.length, 2);
});

test("cột và thứ tự đã lưu bỏ qua trường không còn hoặc không được xem", async () => {
  const saved = { columns: ["phong", "luong", "truong_da_bo"], sort: ["-truong_da_bo", "luong", "-ho_ten"], filters: [] };
  readFrom({ screensOf: async () => ({ nhan_vien: saved }) });

  assert.deepEqual(await settingsOf(as(CLERK).staff, { name: "" }), { columns: ["phong"], sort: ["-ho_ten"], filters: [] });
  assert.deepEqual((await settingsOf(as(ACCOUNTANT).staff, { name: "" })).sort, ["luong", "-ho_ten"]);
});
