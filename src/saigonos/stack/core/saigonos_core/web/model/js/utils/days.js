// SPDX-License-Identifier: Apache-2.0
const DAY = /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$/;
const TIME = /^(\d{1,2})[:h](\d{2})$/;

const two = (text) => text.padStart(2, "0");

export function dayText(day) {
  return day.split("-").reverse().join("/");
}

export function localText(local) {
  const [day, time] = local.split("T");
  return time ? `${dayText(day)} ${time}` : dayText(day);
}

function dayIn(text) {
  const [, day, month, year] = DAY.exec(text) ?? [];
  if (!day) {
    return null;
  }
  const found = `${year}-${two(month)}-${two(day)}`;
  const date = new Date(`${found}T00:00:00Z`);
  return !Number.isNaN(date.getTime()) && date.toISOString().startsWith(found) ? found : null;
}

function timeIn(text) {
  const [, hour, minute] = TIME.exec(text ?? "") ?? [];
  return hour && Number(hour) < 24 && Number(minute) < 60 ? `${two(hour)}:${minute}` : null;
}

export function localIn(text, timed) {
  const [first, second, ...rest] = text.trim().split(/\s+/);
  const day = dayIn(first);
  if (!timed) {
    return second === undefined ? day : null;
  }
  const time = timeIn(second);
  return day && time && rest.length === 0 ? `${day}T${time}` : null;
}
