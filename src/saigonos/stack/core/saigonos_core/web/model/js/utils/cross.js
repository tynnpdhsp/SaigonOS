// SPDX-License-Identifier: Apache-2.0
import { tidy } from "./formulas.js";
import { eachOf, inOrder, titleOf } from "./groups.js";
import { bucketsBetween } from "./periods.js";

const MOST_BUCKETS = 60;
const ADDED = new Set(["count", "sum"]);

// Các giá trị của một chiều theo thứ tự. Chiều theo ngày có đủ mọi kỳ từ kỳ đầu tới kỳ cuối
export function keysAlong(entity, side, keys, names) {
  const title = (key) => titleOf(entity, side, key, names);
  const found = inOrder(entity, side, [...new Set(keys)], title);
  const each = eachOf(entity, side);
  const days = found.filter((key) => key !== null);
  if (!each || days.length < 2) {
    return found.map((key) => ({ key, title: title(key) }));
  }
  const filled = bucketsBetween(each, days[0], days.at(-1), MOST_BUCKETS);
  return [...(filled.length < MOST_BUCKETS ? filled : days), ...found.filter((key) => key === null)].map((key) => ({ key, title: title(key) }));
}

const together = (values) => (values.length === 0 ? null : values.reduce((sum, value) => tidy(sum + value), 0));

// Bảng hai chiều kèm tổng. Trung bình, nhỏ nhất, lớn nhất không cộng được nên lấy tổng đã tính riêng
export function crossed({ groups, rows, columns, take, sums }) {
  const cells = new Map(groups.map(({ keys, values }) => [JSON.stringify(keys), values[0]]));
  const at = (row, column) => cells.get(JSON.stringify(column === undefined ? [row] : [row, column])) ?? null;
  const known = (values) => values.filter((value) => value !== null);
  if (columns === null) {
    const values = rows.map(({ key }) => at(key));
    return { body: values.map((value) => [value]), across: null, down: null, whole: ADDED.has(take) ? together(known(values)) : sums.whole };
  }
  const body = rows.map((row) => columns.map((column) => at(row.key, column.key)));
  if (!ADDED.has(take)) {
    return { body, across: rows.map(({ key }) => sums.rows.get(key) ?? null), down: columns.map(({ key }) => sums.columns.get(key) ?? null), whole: sums.whole };
  }
  return {
    body,
    across: body.map((line) => together(known(line))),
    down: columns.map((_, index) => together(known(body.map((line) => line[index])))),
    whole: together(known(body.flat())),
  };
}

export const isAdded = (take) => ADDED.has(take);
