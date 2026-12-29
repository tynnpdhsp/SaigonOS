// SPDX-License-Identifier: Apache-2.0
const ZONE = "Asia/Ho_Chi_Minh";
const OFFSET = "+07:00";
const NBSP = "\u00a0";
const UNITS = ["byte", "KB", "MB", "GB", "TB"];
const numbers = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 });
const days = new Intl.DateTimeFormat("vi-VN", { timeZone: ZONE, day: "2-digit", month: "2-digit", year: "numeric" });
const times = new Intl.DateTimeFormat("vi-VN", { timeZone: ZONE, hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const weekdays = new Intl.DateTimeFormat("vi-VN", { timeZone: ZONE, weekday: "long" });

export function moment(value) {
  const at = new Date(value);
  return `${times.format(at)}${NBSP}${days.format(at)}`;
}

const local = new Intl.DateTimeFormat("sv-SE", { timeZone: ZONE, dateStyle: "short", timeStyle: "short" });

export const toLocal = (value) => local.format(new Date(value)).replace(" ", "T");
export const fromLocal = (value) => `${value}:00${OFFSET}`;

export function today() {
  const now = new Date();
  const weekday = weekdays.format(now);
  return `${weekday.charAt(0).toUpperCase()}${weekday.slice(1)}, ${days.format(now)}`;
}

export function size(bytes) {
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${numbers.format(value)}${NBSP}${UNITS[unit]}`;
}

export function fullName(person) {
  const parts = [person.lastName ?? person.family_name, person.firstName ?? person.given_name];
  const name = parts.map((part) => part?.trim()).filter(Boolean).join(" ");
  return name || person.username || person.preferred_username || "";
}
