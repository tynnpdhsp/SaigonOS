// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { beforeText, bucketsBetween, bucketText, PERIODS, rangeOf, span } = await import(`${WEB}model/js/utils/periods.js`);
const { asked, holdsFilter, limitText, readLimit, resolved } = await import(`${WEB}model/js/utils/filters.js`);
const { daysShown, placed, shifted } = await import(`${WEB}model/js/utils/calendar.js`);
const { crossed, keysAlong } = await import(`${WEB}model/js/utils/cross.js`);
const { askedIn, pathFor } = await import(`${WEB}model/js/utils/asked.js`);
const { limitTitle } = await import(`${WEB}model/js/utils/limits.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);

const model = new Model(DESCRIBED.records, { sub: "ha", realm_access: { roles: ["so-ho-so.van-thu"] } });
const entity = model.entity("ho_so");
const screen = (name) => entity.screen(name);

test("a period runs from its first day to the first day of the next one", () => {
  const found = Object.fromEntries(PERIODS.map(({ value }) => [value, rangeOf(value, "2026-12-30")]));
  assert.deepEqual(found, {
    today: ["2026-12-30", "2026-12-31"],
    this_week: ["2026-12-28", "2027-01-04"],
    last_week: ["2026-12-21", "2026-12-28"],
    next_week: ["2027-01-04", "2027-01-11"],
    this_month: ["2026-12-01", "2027-01-01"],
    last_month: ["2026-11-01", "2026-12-01"],
    next_month: ["2027-01-01", "2027-02-01"],
    this_quarter: ["2026-10-01", "2027-01-01"],
    last_quarter: ["2026-07-01", "2026-10-01"],
    this_year: ["2026-01-01", "2027-01-01"],
    last_year: ["2025-01-01", "2026-01-01"],
  });
  assert.deepEqual(span("week", "2026-12-28"), span("week", "2027-01-03"));
  assert.deepEqual(span("month", "2024-02-29"), ["2024-02-01", "2024-03-01"]);
});

test("the period before is one step back", () => {
  assert.deepEqual(rangeOf("this_month", "2026-01-15", 1), ["2025-12-01", "2026-01-01"]);
  assert.deepEqual(rangeOf("this_week", "2026-12-30", 1), ["2026-12-21", "2026-12-28"]);
  assert.equal(beforeText("this_quarter"), "quý trước");
});

test("a chart by time has every period between the first and the last", () => {
  assert.deepEqual(bucketsBetween("month", "2026-11-01", "2027-02-01", 60), ["2026-11-01", "2026-12-01", "2027-01-01", "2027-02-01"]);
  assert.equal(bucketsBetween("day", "2020-01-01", "2026-01-01", 60).length, 60);
  assert.deepEqual(["day", "week", "month", "quarter", "year"].map((each) => bucketText(each, "2026-10-01")), ["01/10/2026", "Tuần 01/10/2026", "10/2026", "Quý 4/2026", "2026"]);
});

const NOW = { me: "ha", day: "2026-12-30" };

test("conditions of a screen become filters with real values", () => {
  const plain = (condition, kind) => resolved(asked(condition, kind), kind, NOW);
  assert.deepEqual(plain({ field: "han", value: "this_month" }, "date"), [["han", "gte", "2026-12-01"], ["han", "lt", "2027-01-01"]]);
  assert.deepEqual(plain({ field: "luc", value: "today" }, "datetime"), [["luc", "gte", "2026-12-30T00:00:00+07:00"], ["luc", "lt", "2026-12-31T00:00:00+07:00"]]);
  assert.deepEqual(plain({ field: "han", op: "<", value: "today" }, "date"), [["han", "lt", "2026-12-30"]]);
  assert.deepEqual(plain({ field: "owner", value: "me" }, "person"), [["owner", "eq", "ha"]]);
  assert.deepEqual(plain({ field: "ten", value: "me" }, "text"), [["ten", "eq", "me"]]);
  assert.deepEqual(plain({ field: "ten", op: "empty" }, "text"), [["ten", "null", null]]);
  const [[, , now]] = plain({ field: "luc", op: "<", value: "now" }, "datetime");
  assert.ok(Math.abs(Date.parse(now) - Date.now()) < 5000);
});

test("a filter survives the address bar", () => {
  for (const limit of [["loai", "in", ["don", "thu"]], ["han", "during", "this_week"], ["so_tien", "gte", "1.5"], ["den_luc", "lt", "2026-12-01T00:00:00+07:00"], ["nhan", "null", null], ["owner", "eq", "me"]]) {
    assert.deepEqual(readLimit(entity, limitText(limit)), limit);
  }
  assert.deepEqual(["la.eq.1", "loai.like.x", "han.during.mai"].map((text) => readLimit(entity, text)), [null, null, null]);
});

test("the address keeps the screen, the words, the sorts and the filters", () => {
  const path = pathFor(entity, { screen: screen("lich"), search: "đơn", sort: ["-han"], page: 3, limits: [["loai", "eq", "don"]], day: "2026-12-30", span: "tuan" });
  const found = askedIn(entity, new URLSearchParams(path.split("?")[1]));
  assert.deepEqual([found.screen.name, found.search, found.sort, found.page, found.limits, found.day, found.span], ["lich", "đơn", ["-han"], 3, [["loai", "eq", "don"]], "2026-12-30", "tuan"]);
  assert.equal(pathFor(entity, { screen: screen("dang_mo") }), "du-lieu/ho_so");
  const odd = askedIn(entity, new URLSearchParams("man=la&xep=la,-han&trang=-2&ngay=mai&loc=la.eq.1"));
  assert.deepEqual([odd.screen.name, odd.sort, odd.page, odd.day, odd.limits], ["dang_mo", ["-han"], 1, null, []]);
});

test("a filter reads as a sentence", () => {
  const titles = [["loai", "in", ["don", "thu"]], ["han", "during", "this_week"], ["han", "gte", "2026-12-01"], ["so_tien", "lte", "1200000"], ["nguoi", "eq", "me"], ["nguoi", "eq", "x"], ["nhan", "null", null], ["xong", "eq", "true"]].map((limit) => limitTitle(entity, limit, () => "Lê Quốc Đạt"));
  assert.deepEqual(titles, [
    "Loại: Đơn, Thư mời",
    "Hạn xử lý hồ sơ: tuần này",
    "Hạn xử lý hồ sơ: từ 01/12/2026",
    "Số tiền: đến 1.200.000\u00a0đồng",
    "Người xử lý: tôi",
    "Người xử lý: Lê Quốc Đạt",
    "Nhãn: để trống",
    "Đã xong: Có",
  ]);
});

test("empty cells pass only the filters that ask for them", () => {
  assert.deepEqual([["x", "eq", 1], ["x", "neq", 1], ["x", "lt", 1], ["x", "null", null], ["x", "set", null], ["x", "in", [1]]].map((filter) => holdsFilter("number", null, filter)), [false, true, false, true, false, false]);
});

test("the month shows full weeks and the week shows seven days", () => {
  const month = daysShown("2026-12-30", false);
  assert.deepEqual([month.length, month[0], month.at(-1)], [35, "2026-11-30", "2027-01-03"]);
  assert.deepEqual([daysShown("2027-02-10", false).length, daysShown("2026-12-30", true)], [28, ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03"]]);
});

test("a row covers every day up to its end and moves as a whole", () => {
  const where = { date: "tu", until: "den" };
  const rows = [
    { id: 1, tu: "2026-12-28", den: "2026-12-30" },
    { id: 2, tu: "2026-12-30", den: null },
    { id: 3, tu: "2026-12-31", den: "2026-12-29" },
  ];
  const cells = placed(rows, where, ["2026-12-28", "2026-12-29", "2026-12-30", "2026-12-31"]);
  assert.deepEqual([...cells.values()].map((items) => items.map(({ row }) => row.id)), [[1], [1], [1, 2], [3]]);
  assert.deepEqual(shifted(rows[0], where, 3), { tu: "2026-12-31", den: "2027-01-02" });
  assert.deepEqual(shifted({ tu: "2026-12-31T08:30:00+07:00", den: null }, where, 1), { tu: "2027-01-01T08:30:00+07:00" });
});

const GROUPS = [
  { keys: ["thu", "2026-10-01"], values: [2] },
  { keys: ["don", "2026-12-01"], values: [5] },
  { keys: [null, "2026-12-01"], values: [1] },
];

test("a report has rows in the declared order, every month and totals", () => {
  const rows = keysAlong(entity, { field: "loai" }, GROUPS.map(({ keys }) => keys[0]), {});
  const columns = keysAlong(entity, { field: "han", each: "month" }, GROUPS.map(({ keys }) => keys[1]), {});
  assert.deepEqual(rows.map(({ title }) => title), ["Đơn", "Thư mời", "Chưa có"]);
  assert.deepEqual(columns.map(({ title }) => title), ["10/2026", "11/2026", "12/2026"]);
  assert.deepEqual(crossed({ groups: GROUPS, rows, columns, take: "sum", sums: {} }), { body: [[null, null, 5], [2, null, null], [null, null, 1]], across: [5, 2, 1], down: [2, null, 6], whole: 8 });
});

test("averages keep the totals that the database worked out", () => {
  const rows = [{ key: "don" }, { key: "thu" }];
  const columns = [{ key: "2026-12-01" }];
  const sums = { rows: new Map([["don", 5]]), columns: new Map([["2026-12-01", 4]]), whole: 3.5 };
  const table = crossed({ groups: GROUPS, rows, columns, take: "avg", sums });
  assert.deepEqual([table.across, table.down, table.whole], [[5, null], [4], 3.5]);
});
