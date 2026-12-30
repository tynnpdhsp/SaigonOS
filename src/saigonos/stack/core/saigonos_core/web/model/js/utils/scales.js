// SPDX-License-Identifier: Apache-2.0
const NBSP = "\u00a0";
const STEPS = [1, 2, 2.5, 5, 10];
const SIZES = [
  [1_000_000_000, "tỷ"],
  [1_000_000, "triệu"],
  [10_000, "nghìn", 1_000],
];
const numbers = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });

// Số gọn cho trục của biểu đồ, ví dụ 1,5 triệu
export function compact(value) {
  const [least, word, unit = least] = SIZES.find(([size]) => Math.abs(value) >= size) ?? [];
  return least ? `${numbers.format(value / unit)}${NBSP}${word}` : numbers.format(value);
}

// Các vạch tròn số từ giá trị nhỏ nhất tới lớn nhất, luôn có vạch 0
export function ticksFor(values, count = 4) {
  const [low, high] = [Math.min(0, ...values), Math.max(0, ...values)];
  const rough = (high - low || 1) / count;
  const power = 10 ** Math.floor(Math.log10(rough));
  const whole = values.every(Number.isInteger);
  const step = Math.max(STEPS.find((item) => item * power >= rough) * power, whole ? 1 : 0);
  const first = Math.floor(low / step);
  const last = Math.max(Math.ceil(high / step), first + 1);
  return Array.from({ length: last - first + 1 }, (_, index) => Number(((first + index) * step).toPrecision(12)));
}

// Bỏ bớt nhãn của trục ngang khi không đủ chỗ
export function everyLabel(titles, band) {
  const widest = Math.max(...titles.map((title) => title.length)) * 7.5 + 12;
  return Math.max(1, Math.ceil(widest / band));
}
