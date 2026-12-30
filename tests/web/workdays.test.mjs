// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { WEB } from "./env.mjs";

const { spansOf, withoutSpan, withSpan } = await import(`${WEB}console/js/model/workdays.js`);
const TET = { from: "2027-02-05", to: "2027-02-08", title: "Tết Nguyên đán" };

test("các ngày liền nhau cùng tên hiện thành một khoảng, kể cả qua tháng", () => {
  const days = withSpan(withSpan([], TET), { from: "2027-04-30", to: "2027-05-01", title: "Nghỉ lễ" });

  assert.equal(days.length, 6);
  assert.deepEqual(spansOf(days), [TET, { from: "2027-04-30", to: "2027-05-01", title: "Nghỉ lễ" }]);
});

test("ngày nhập lại nhận tên mới, bỏ một khoảng thì còn các ngày khác", () => {
  const days = withSpan(withSpan([], TET), { from: "2027-02-08", to: "2027-02-08", title: "Nghỉ bù" });

  assert.deepEqual(spansOf(days).map((span) => [span.from, span.to, span.title]), [["2027-02-05", "2027-02-07", "Tết Nguyên đán"], ["2027-02-08", "2027-02-08", "Nghỉ bù"]]);
  assert.deepEqual(withoutSpan(days, { from: "2027-02-05", to: "2027-02-07" }).map((item) => item.day), ["2027-02-08"]);
});

test("khoảng ngược hoặc quá dài không được nhận", () => {
  assert.equal(withSpan([], { from: "2027-02-08", to: "2027-02-05", title: "x" }), null);
  assert.equal(withSpan([], { from: "2027-01-01", to: "2027-12-31", title: "x" }), null);
});
