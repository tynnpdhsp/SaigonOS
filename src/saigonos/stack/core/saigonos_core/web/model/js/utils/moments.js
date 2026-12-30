// SPDX-License-Identifier: Apache-2.0
import { fromLocal, toLocal } from "../../../shared/js/utils/format.js";

export const DAY = 86_400_000;
export const HOUR = 3_600_000;

const localDay = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short" });

export const today = () => localDay.format(new Date());
export const dayOf = (moment) => localDay.format(new Date(moment));
export const dayNumber = (day) => Date.parse(`${day}T00:00:00Z`) / DAY;
export const dayAt = (number) => new Date(number * DAY).toISOString().slice(0, 10);
export const clockSeconds = (time) => time.split(":").reduce((sum, part) => sum * 60 + Number(part), 0) * (time.length > 5 ? 1 : 60);
export const momentAt = (milliseconds) => fromLocal(toLocal(milliseconds));

// Ngày làm việc thứ count tính từ một ngày. Ngày đó rơi vào cuối tuần thì tính từ thứ Hai sau
export function workday(count, from) {
  const number = dayNumber(from);
  const weekday = (number + 3) % 7;
  const place = Math.min(weekday, 5) + count;
  return dayAt(number - weekday + Math.floor(place / 5) * 7 + (((place % 5) + 5) % 5));
}

export function defaultOf(field, person) {
  if (field.type === "date" && field.default === "today") {
    return today();
  }
  if (field.type === "person") {
    if (field.default !== "me") {
      return null;
    }
    return field.many ? [person.id] : person.id;
  }
  return field.type === "datetime" && field.default === "now" ? new Date().toISOString() : (field.default ?? null);
}
