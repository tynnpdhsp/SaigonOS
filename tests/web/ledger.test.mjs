// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { memorySource } = await import(`${WEB}model/js/services/memory.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);
const { explained } = await import(`${WEB}shared/js/utils/errors.js`);
const { ledger } = await import(`${WEB}model/js/utils/ledger.js`);
const { sampleTables } = await import(`${WEB}model/js/utils/samples.js`);
const { today } = await import(`${WEB}model/js/utils/moments.js`);

const YEAR = today().slice(0, 4);
const LATER = { ngay_can: "2999-01-01" };
let model;
let source;
let tables;
const entity = (name) => model.entity(name);

beforeEach(async () => {
  tables = {};
  model = new Model(DESCRIBED.shop, { sub: "toi", preferred_username: "tmanh", realm_access: { roles: ["mua-sam.quan-ly"] } });
  source = memorySource(model, tables, () => {});
  await source.createRow(entity("mat_hang"), { ten: "Giấy A4", don_gia: 70_000, ton_dau: 100 });
  await source.createRow(entity("phong"), { ten: "Phòng họp số 1", suc_chua: 12 });
});

const refusal = (work, name) =>
  work.then(
    () => null,
    (error) => explained(error, model, entity(name)).text,
  );
const order = (values, lines) => source.createRow(entity("de_nghi"), { noi_dung: "Giấy", trang_thai: "soan", ...LATER, ...values }, { dong_hang: lines });
const lines = async (id) => (await source.linesOf(model, entity("dong_hang"), id)).map(({ so_luong: count, don_gia: price, thanh_tien: money }) => [count, price, money]);

test("dòng con, tổng tiền, thuế và mã được tính như trong cơ sở dữ liệu", async () => {
  const id = await order({}, [{ mat_hang: 1, so_luong: 2 }, { mat_hang: 1, so_luong: 3 }]);
  await order({}, [{ mat_hang: 1, so_luong: 1 }]);

  const row = await source.rowOf(model, entity("de_nghi"), id);
  const goods = await source.rowOf(model, entity("mat_hang"), 1);
  assert.deepEqual(await lines(id), [[2, 70_000, 140_000], [3, 70_000, 210_000]]);
  assert.deepEqual([row.so, row.so_dong, row.tong_tien, row.thue], [`DN-${YEAR}-0001`, 2, 350_000, 35_000]);
  assert.deepEqual([goods.da_dat, goods.con_lai], [6, 94]);
  assert.equal(tables.de_nghi[1].so, `DN-${YEAR}-0002`);
});

test("dòng con giữ đơn giá cũ cho tới khi chọn mặt hàng khác", async () => {
  const id = await order({}, [{ mat_hang: 1, so_luong: 2 }]);
  await source.updateRow(entity("mat_hang"), { id: 1 }, { don_gia: 80_000 });
  await source.createRow(entity("mat_hang"), { ten: "Bút", don_gia: 5_000, ton_dau: 9 });
  const [{ id: line }] = tables.dong_hang;
  const change = (values) => source.updateRow(entity("de_nghi"), { id }, { noi_dung: "Giấy A4" }, { dong_hang: [{ id: line, ...values }] });

  await change({ mat_hang: 1, so_luong: 5 });
  const kept = await lines(id);
  await change({ mat_hang: 2, so_luong: 5 });

  assert.deepEqual([kept, await lines(id)], [[[5, 70_000, 350_000]], [[5, 5_000, 25_000]]]);
});

test("lần lưu sai quy tắc báo đúng câu đã khai và không để lại gì", async () => {
  const before = structuredClone(tables);

  assert.equal(await refusal(order({}, []), "de_nghi"), "Đề nghị phải có ít nhất một dòng hàng.");
  assert.equal(await refusal(order({}, [{ mat_hang: 1, so_luong: 101 }]), "de_nghi"), "Số lượng đặt vượt quá số còn lại.");
  assert.equal(await refusal(order({ ngay_can: "2020-01-01" }, [{ mat_hang: 1, so_luong: 1 }]), "de_nghi"), "Ngày cần phải từ hôm nay trở đi.");
  assert.equal(await refusal(order({ trang_thai: "tu_choi" }, [{ mat_hang: 1, so_luong: 1 }]), "de_nghi"), "Hãy nhập giá trị.");
  assert.equal(await refusal(order({}, [{ so_luong: 1 }]), "de_nghi"), "Dòng hàng, mặt hàng: hãy nhập giá trị.");
  assert.deepEqual({ de_nghi: [], dong_hang: [], ...tables }, { de_nghi: [], dong_hang: [], ...before });
});

test("trường không hiện thì để trống", async () => {
  const id = await order({ trang_thai: "tu_choi", ly_do: "Hết kinh phí" }, [{ mat_hang: 1, so_luong: 1 }]);
  const refused = tables.de_nghi[0].ly_do;
  await source.updateRow(entity("de_nghi"), { id }, { trang_thai: "duyet" });

  assert.deepEqual([refused, tables.de_nghi[0].ly_do], ["Hết kinh phí", null]);
});

test("đặt phòng trùng giờ bị từ chối, nối tiếp nhau hoặc đã hủy thì được", async () => {
  const book = (from, to, more = {}) =>
    refusal(source.createRow(entity("dat_phong"), { phong: 1, bat_dau: `2027-03-01T${from}:00+07:00`, ket_thuc: `2027-03-01T${to}:00+07:00`, da_huy: false, ...more }), "dat_phong");

  assert.equal(await book("09:00", "10:30"), null);
  assert.equal(await book("10:30", "11:30"), null);
  assert.equal(await book("10:00", "11:00"), "Phòng đã có người đặt trong khoảng giờ này.");
  assert.equal(await book("10:00", "11:00", { da_huy: true }), null);
  assert.equal(await book("14:00", "13:00"), "Kết thúc phải sau Bắt đầu.");
  assert.equal(await book("14:00", "15:00", { so_nguoi: 13 }), "Số người vượt quá sức chứa của phòng.");
  assert.deepEqual([tables.dat_phong[0].so_gio, tables.dat_phong[0].tom_tat], [1.5, "Phòng họp số 1 lúc 01/03/2027 09:00"]);
});

test("xóa dòng cha xóa luôn dòng con và trả lại số đã đặt", async () => {
  const id = await order({}, [{ mat_hang: 1, so_luong: 4 }]);
  const blocked = await refusal(source.deleteRow(entity("mat_hang"), { id: 1 }), "mat_hang");
  await source.deleteRow(entity("de_nghi"), { id });

  assert.equal(blocked, "Dữ liệu này đang được dùng ở phần dòng hàng nên chưa xóa được.");
  assert.deepEqual([tables.dong_hang, tables.mat_hang[0].da_dat], [[], 0]);
});

test("dữ liệu mẫu có dòng con, mã và số liệu đã tính", () => {
  const made = sampleTables(model.entities);
  ledger(model, made).fill();

  const [first] = made.de_nghi;
  const own = made.dong_hang.filter((row) => row.parent === first.id);
  assert.match(first.so, /^DN-\d{4}-0001$/);
  assert.equal(first.so_dong, own.length);
  assert.equal(first.tong_tien, own.reduce((sum, row) => sum + row.thanh_tien, 0));
  assert.ok(made.dong_hang.length > made.de_nghi.length && own.every((row) => row.thanh_tien === row.so_luong * row.don_gia));
  assert.ok(made.de_nghi.every((row) => Array.isArray(row.nhan) && (row.ly_do === null) === (row.trang_thai !== "tu_choi")));
});
