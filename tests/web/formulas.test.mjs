// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { formulaValue, rounded } = await import(`${WEB}model/js/utils/formulas.js`);
const { holds } = await import(`${WEB}model/js/utils/conditions.js`);
const { fields, formulas, conditions } = JSON.parse(readFileSync(new URL("../formulas.json", import.meta.url), "utf8"));

test("Công thức cho cùng kết quả với PostgreSQL", () => {
  formulas.forEach(({ formula, values, result, decimals = 2 }, index) => {
    const found = formulaValue({ ...DESCRIBED.formulas[index], decimals }, (name) => values[name]);
    assert.deepEqual([formula, found], [formula, result]);
  });
});

test("Điều kiện cho cùng kết quả với PostgreSQL", () => {
  for (const { condition, values, result, unknown = result } of conditions) {
    const row = { kindOf: (name) => fields[name].kind, valueOf: (name) => values[name] };
    const found = [holds(condition, row), holds(condition, row, true)];
    assert.deepEqual([condition, ...found], [condition, result, unknown]);
  }
});

test("Số lẻ được làm tròn như trong cơ sở dữ liệu", () => {
  assert.deepEqual([rounded(1.005, 2), rounded(-2.5), rounded(0.1 + 0.2, 1), rounded(null, 2)], [1.01, -3, 0.3, null]);
});
