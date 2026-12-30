// SPDX-License-Identifier: Apache-2.0
import { DAY, dayAt, dayNumber, dayOf, momentAt } from "./moments.js";
import { span } from "./periods.js";

// Các tuần đầy đủ chứa tháng, hoặc đúng một tuần
export function daysShown(day, week) {
  const [first, next] = week ? span("week", day) : [span("week", span("month", day)[0])[0], span("week", dayAt(dayNumber(span("month", day)[1]) - 1))[1]];
  return Array.from({ length: dayNumber(next) - dayNumber(first) }, (_, index) => dayAt(dayNumber(first) + index));
}

const localDay = (value) => (value.length === 10 ? value : dayOf(value));

export function daysOf(row, { date, until }) {
  const first = localDay(row[date]);
  const last = until && row[until] ? localDay(row[until]) : first;
  return [first, last < first ? first : last];
}

export function placed(rows, screen, days) {
  const cells = new Map(days.map((day) => [day, []]));
  for (const row of rows) {
    const [first, last] = daysOf(row, screen);
    for (const [day, items] of cells) {
      if (day >= first && day <= last) {
        items.push({ row, first: day === first, last: day === last });
      }
    }
  }
  return cells;
}

const moved = (value, days) => (value.length === 10 ? dayAt(dayNumber(value) + days) : momentAt(Date.parse(value) + days * DAY));

// Kéo một dòng sang ngày khác thì cả lúc bắt đầu và lúc kết thúc cùng dời
export function shifted(row, { date, until }, days) {
  return { [date]: moved(row[date], days), ...(until && row[until] ? { [until]: moved(row[until], days) } : {}) };
}
