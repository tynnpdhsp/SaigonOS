// SPDX-License-Identifier: Apache-2.0
const DAY = 86_400_000;
const LONGEST = 60;

const numberOf = (day) => Date.parse(`${day}T00:00:00Z`) / DAY;
const dayAt = (number) => new Date(number * DAY).toISOString().slice(0, 10);

// Các ngày liền nhau cùng tên hiện thành một khoảng
export function spansOf(days) {
  const spans = [];
  for (const { day, title } of [...days].sort((first, second) => first.day.localeCompare(second.day))) {
    const last = spans.at(-1);
    if (last && last.title === title && numberOf(day) === numberOf(last.to) + 1) {
      last.to = day;
    } else {
      spans.push({ from: day, to: day, title });
    }
  }
  return spans;
}

export function withSpan(days, { from, to, title }) {
  const count = numberOf(to) - numberOf(from) + 1;
  if (count < 1 || count > LONGEST) {
    return null;
  }
  const added = Array.from({ length: count }, (_, index) => ({ day: dayAt(numberOf(from) + index), title }));
  const taken = new Set(added.map((item) => item.day));
  return [...days.filter((item) => !taken.has(item.day)), ...added].sort((first, second) => first.day.localeCompare(second.day));
}

export const withoutSpan = (days, { from, to }) => days.filter(({ day }) => day < from || day > to);
