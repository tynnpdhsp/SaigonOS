// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { memorySource } = await import(`${WEB}model/js/services/memory.js`);
const { readFrom } = await import(`${WEB}model/js/services/rows.js`);
const { limitQuery } = await import(`${WEB}model/js/services/remote.js`);
const { currentSheet, importRows, readTargets, rowsByKey } = await import(`${WEB}model/js/services/sheets.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);
const { groupsOf, itemFrom, keysOf, matchedTargets, mayImport, targetsOf } = await import(`${WEB}model/js/utils/sheetplan.js`);

const TITLES = ["Số", "Nội dung", "Mặt hàng", "Dòng hàng: Số lượng"];
let model;
let orders;
let tables;
const as = (role) => new Model(DESCRIBED.shop, { sub: "toi", preferred_username: "tmanh", realm_access: { roles: [role] } });
const rowsOf = (...cells) => cells.map((item, index) => ({ line: index + 2, cells: item }));

beforeEach(async () => {
  tables = {};
  model = as("mua-sam.quan-ly");
  orders = model.entity("de_nghi");
  const source = memorySource(model, tables, () => {});
  readFrom(source);
  for (const [ten, don_gia] of [["Giấy A4", 70_000], ["Bút bi", 5_000]]) {
    await source.createRow(model.entity("mat_hang"), { ten, don_gia, ton_dau: 100 });
  }
  const lines = [{ mat_hang: 1, so_luong: 2 }, { mat_hang: 2, so_luong: 10 }];
  await source.createRow(orders, { noi_dung: "Văn phòng phẩm", trang_thai: "soan" }, { dong_hang: lines });
});

async function planned(titles, rows, key) {
  const targets = targetsOf(orders);
  const places = matchedTargets(targets, titles);
  const readers = await readTargets(model, targets, places);
  const at = places[targets.findIndex(({ field, part }) => part === null && field.name === key)];
  return Promise.all(
    groupsOf(rowsOf(...rows), targets, places, key).map(async (group) => {
      const value = key === null ? null : (group.cells[at] ?? null);
      const known = value === null ? new Map() : await rowsByKey(model, orders, key, [value]);
      return itemFrom(group, readers, { key, value, row: known.get(value) ?? null });
    }),
  );
}

test("cột của file ghép được với trường của bảng và của bảng con", () => {
  const targets = targetsOf(orders);
  const places = matchedTargets(targets, TITLES);
  const found = targets.filter((_, index) => places[index] !== null).map(({ title }, index) => [title, places.filter((at) => at !== null)[index]]);

  assert.deepEqual(found, [["Số", 0], ["Nội dung", 1], ["Dòng hàng: Mặt hàng", 2], ["Dòng hàng: Số lượng", 3]]);
  assert.deepEqual(keysOf(orders).map(({ name }) => name), ["so"]);
  assert.deepEqual([mayImport(orders), mayImport(as("mua-sam.nhan-vien").entity("mat_hang"))], [true, false]);
});

test("ô của dòng cha để trống hoặc lặp lại đúng số thì vẫn là một dòng cha", () => {
  const targets = targetsOf(orders);
  const places = matchedTargets(targets, TITLES);
  const rows = rowsOf(["A", "Một", "Giấy A4", 1], [null, null, "Bút bi", 2], ["B", "Hai", "Giấy A4", 3], ["B", "Hai", "Bút bi", 4], [null, "Ba", "Bút bi", 5]);

  assert.deepEqual(groupsOf(rows, targets, places, "so").map((group) => [group.line, group.rows.length]), [[2, 2], [4, 2], [6, 1]]);
  assert.deepEqual(groupsOf(rows, targets, places, null).map((group) => group.rows.length), [2, 1, 1, 1]);
});

test("dòng đang có chỉ đổi các ô có giá trị, dòng mới có đủ giá trị mặc định", async () => {
  const [{ so }] = tables.de_nghi;
  const [old, fresh] = await planned(TITLES, [[so, null, "Bút bi", 3], [null, "Mới", "Giấy A4", 1]], "so");

  assert.deepEqual(old, { item: { key: so, data: {}, lines: { dong_hang: [{ mat_hang: 2, so_luong: 3 }] } }, problems: [] });
  assert.deepEqual([fresh.item.data.noi_dung, fresh.item.data.trang_thai, "so" in fresh.item.data, fresh.problems], ["Mới", "soan", false, []]);
  const [wrong] = await planned(TITLES, [[null, "Sai", "Giấy A4", 1], [null, null, "Tẩy", "nhiều"]], "so");
  assert.deepEqual(wrong.problems, ['Dòng 3, Mặt hàng: "Tẩy" không tìm thấy dữ liệu này', 'Dòng 3, Số lượng: "nhiều" không phải là số']);
});

test("dữ liệu tải về sửa rồi nhập lại thì chỉ dòng có thay đổi được cập nhật", async () => {
  const { columns, rows } = await currentSheet(model, orders, 100);
  const titles = columns.map(({ title }) => title);
  const at = (title) => titles.indexOf(title);
  assert.deepEqual(rows.map((row) => [row[at("Số")], row[at("Dòng hàng: Mặt hàng")], row[at("Dòng hàng: Số lượng")]]), [[tables.de_nghi[0].so, "Giấy A4", 2], [null, "Bút bi", 10]]);

  rows[0][at("Nội dung")] = "Văn phòng phẩm quý I";
  rows[1][at("Dòng hàng: Số lượng")] = 12;
  const items = (await planned(titles, rows, "so")).map(({ item }) => item);
  const told = [];
  const results = await importRows(orders, "so", [...items, { key: "DN-2000-0009", data: { noi_dung: "Không có" } }], (count) => told.push(count));

  assert.deepEqual(results.map(({ done, code }) => done ?? code), ["changed", "PT404"]);
  assert.deepEqual([tables.de_nghi.length, tables.de_nghi[0].noi_dung, tables.de_nghi[0].tong_tien, told], [1, "Văn phòng phẩm quý I", 200_000, [2]]);
  const [same] = await importRows(orders, "so", [{ key: tables.de_nghi[0].so, data: { noi_dung: "Văn phòng phẩm quý I" } }], () => {});
  assert.equal(same.done, "same");
});

test("tìm dòng đang có theo tên dài thì chia thành nhiều lời gọi, vì cổng API từ chối địa chỉ quá 8 KB", async () => {
  const names = Array.from({ length: 450 }, (_, at) => `Trường Tiểu học Nguyễn Văn Trỗi số ${at}`);
  const asked = [];
  readFrom({ listRows: async (_, entity, { filters: [limit], size }) => (asked.push([limit, size]), { rows: limit[2].map((ten, id) => ({ id, ten })), total: size }) });

  const found = await rowsByKey(model, model.entity("mat_hang"), "ten", [...names, names[0]]);

  assert.deepEqual([...found.keys()], names);
  assert.deepEqual(asked.flatMap(([[, , values]]) => values), names);
  const lengths = asked.map(([limit]) => new URLSearchParams([limitQuery(model.entity("mat_hang"), limit)]).toString().length);
  assert.ok(Math.max(...lengths) < 4100, String(lengths));
  assert.ok(asked.every(([[, , values], size]) => values.length === size && size <= 200));
  asked.length = 0;
  await rowsByKey(model, orders, "so", Array.from({ length: 450 }, (_, at) => at));
  assert.deepEqual(asked.map(([, size]) => size), [200, 200, 50]);
});
