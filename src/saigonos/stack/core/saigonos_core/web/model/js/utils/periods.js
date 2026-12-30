// SPDX-License-Identifier: Apache-2.0
import { dayText } from "../../../shared/js/utils/days.js";
import { DAY, dayAt, dayNumber, today } from "./moments.js";

const MONTHS = { month: 1, quarter: 3, year: 12 };
export const PERIODS = [
  { value: "today", title: "Hôm nay", part: "day", shift: 0 },
  { value: "this_week", title: "Tuần này", part: "week", shift: 0 },
  { value: "last_week", title: "Tuần trước", part: "week", shift: -1 },
  { value: "next_week", title: "Tuần sau", part: "week", shift: 1 },
  { value: "this_month", title: "Tháng này", part: "month", shift: 0 },
  { value: "last_month", title: "Tháng trước", part: "month", shift: -1 },
  { value: "next_month", title: "Tháng sau", part: "month", shift: 1 },
  { value: "this_quarter", title: "Quý này", part: "quarter", shift: 0 },
  { value: "last_quarter", title: "Quý trước", part: "quarter", shift: -1 },
  { value: "this_year", title: "Năm nay", part: "year", shift: 0 },
  { value: "last_year", title: "Năm trước", part: "year", shift: -1 },
];
const BEFORE = { day: "hôm qua", week: "tuần trước", month: "tháng trước", quarter: "quý trước", year: "năm trước" };

export const periodOf = (value) => PERIODS.find((period) => period.value === value) ?? null;

// Ngày đầu của kỳ và ngày đầu của kỳ kế tiếp, tuần bắt đầu từ thứ Hai
export function span(part, day = today(), shift = 0) {
  const number = dayNumber(day);
  if (part === "day") {
    return [dayAt(number + shift), dayAt(number + shift + 1)];
  }
  if (part === "week") {
    const monday = number - ((number + 3) % 7) + shift * 7;
    return [dayAt(monday), dayAt(monday + 7)];
  }
  const size = MONTHS[part];
  const [year, month] = day.split("-").map(Number);
  const first = year * 12 + Math.floor((month - 1) / size) * size + shift * size;
  return [first, first + size].map((count) => dayAt(Date.UTC(Math.floor(count / 12), count % 12, 1) / DAY));
}

export function rangeOf(period, day = today(), back = 0) {
  const { part, shift } = periodOf(period);
  return span(part, day, shift - back);
}

export const beforeText = (period) => BEFORE[periodOf(period).part];

export function bucketText(each, day) {
  const [year, month] = day.split("-");
  switch (each) {
    case "year":
      return year;
    case "quarter":
      return `Quý ${Math.ceil(Number(month) / 3)}/${year}`;
    case "month":
      return `${month}/${year}`;
    case "week":
      return `Tuần ${dayText(day)}`;
    default:
      return dayText(day);
  }
}

// Mọi kỳ từ kỳ đầu tới kỳ cuối, để biểu đồ không bỏ sót kỳ chưa có dữ liệu
export function bucketsBetween(each, first, last, most) {
  const found = [];
  for (let day = first; day <= last && found.length < most; day = span(each, day)[1]) {
    found.push(day);
  }
  return found;
}
