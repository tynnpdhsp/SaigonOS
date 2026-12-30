// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { Model } = await import(`${WEB}model/js/utils/model.js`);
const { figures, same, takenFrom } = await import(`${WEB}model/js/utils/figures.js`);
const { layoutOf } = await import(`${WEB}model/js/utils/layout.js`);
const { decimalsOf, measured, numberIn } = await import(`${WEB}shared/js/utils/numbers.js`);
const { dayIn, momentIn, timeIn } = await import(`${WEB}shared/js/utils/days.js`);

const model = new Model(DESCRIBED.shop, { sub: "toi", realm_access: { roles: ["mua-sam.quan-ly"] } });
const [order, line] = [model.entity("de_nghi"), model.entity("dong_hang")];

test("số liệu lấy từ dòng không được xem thì chờ tới khi lưu", () => {
  const read = (linked, before = null) => {
    const found = figures(line, { before, values: { mat_hang: 1, so_luong: 2 }, linked: () => linked, taken: () => null });
    return [found.valueOf("don_gia"), found.valueOf("thanh_tien")];
  };

  assert.deepEqual(read({ don_gia: 5 }), [5, 10]);
  assert.deepEqual(read(null), [null, 0]);
  assert.deepEqual(read(undefined), [undefined, undefined]);
  assert.deepEqual(read({ don_gia: 9 }, { mat_hang: 1, so_luong: 1, don_gia: 5 }), [5, 10]);
});

test("cách tính của trường tổng", () => {
  const rows = [3, null, 1.5].map((value) => ({ kindOf: () => "number", valueOf: () => value }));
  const take = (kind, more = {}) => takenFrom({ result: "number", rollup: { take: kind, field: "x", where: [] }, ...more }, rows);

  assert.deepEqual([take("count"), take("sum"), take("min"), take("max")], [3, 4.5, 1.5, 3]);
  assert.equal(take("avg", { decimals: 1 }), 2.3);
  assert.equal(takenFrom({ result: "number", rollup: { take: "avg", field: "x", where: [] } }, []), null);
});

test("số liệu của dòng con nằm dưới bảng dòng con", () => {
  const { groups, parts } = layoutOf(order);

  assert.deepEqual(parts.map(({ part, totals }) => [part.name, totals.map(({ name }) => name)]), [["dong_hang", ["so_dong", "tong_tien", "thue"]]]);
  assert.deepEqual(groups.map(({ title, fields }) => [title, fields.length]), [["Thông tin", 8]]);
});

test("giá trị giống nhau dù viết khác dạng", () => {
  const field = (type) => ({ type });

  assert.ok(same(field("datetime"), "2026-12-30T08:00:00+07:00", "2026-12-30T01:00:31+00:00"));
  assert.ok(same(field("time"), "08:30", "08:30:00"));
  assert.ok(same(field("multi_choice"), ["a", "b"], ["b", "a"]));
  assert.ok(!same(field("text"), "Tòa 1", "Tầng 1"));
  assert.ok(same(field("date"), undefined, null));
});

test("đọc số, ngày và giờ người dùng gõ", () => {
  assert.deepEqual([numberIn("1.234.567,5"), numberIn("12.5"), numberIn("abc")], [1_234_567.5, 12.5, null]);
  assert.deepEqual([decimalsOf(1.25), decimalsOf(3), decimalsOf(1e-7)], [2, 0, 7]);
  assert.deepEqual([measured(1500, "đồng"), measured(10, "%"), measured(0.5)], ["1.500\u00a0đồng", "10%", "0,5"]);
  assert.deepEqual([timeIn("8h30"), timeIn("8h"), timeIn("24:00"), timeIn("8:75")], ["08:30", "08:00", null, null]);
  assert.deepEqual([dayIn("9/2/2026"), dayIn("30/02/2026")], ["2026-02-09", null]);
  assert.deepEqual([momentIn("09/02/2026 8:05"), momentIn("09/02/2026")], ["2026-02-09T08:05", null]);
});
