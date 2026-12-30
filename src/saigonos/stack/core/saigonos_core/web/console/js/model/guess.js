// SPDX-License-Identifier: Apache-2.0
import { plain } from "../../../shared/js/utils/names.js";
import { numberIn } from "../../../shared/js/utils/numbers.js";

const DAY = /^(\d{4}-\d{2}-\d{2}|\d{1,2}[/.-]\d{1,2}[/.-]\d{4})$/;
const MOMENT = /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$/;
const HOUR = /^\d{1,2}:\d{2}$/;
const MOMENTS = [["date", DAY], ["datetime", MOMENT], ["time", HOUR]];
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const PHONE = /^\+?[0-9][0-9 .()-]{7,17}[0-9]$/;
const CODED = / (ma|dien thoai|sdt|cccd|cmnd|ma so thue|tai khoan) /;
const ORDER = new Set(["stt", "tt", "so thu tu", "so tt"]);
const YES_NO = new Set(["co", "khong", "x"]);
const MOST_CHOICES = 12;
const LONGEST_CHOICE = 40;
const EACH_CHOICE = 3;
const MOST_KEPT = 100;
const SHORT = 200;
const LONG = 5000;
const LEADING_ZERO = /^-?0\d/;
const SURE = 0.8;

const mostly = (cells, good) => cells.filter(good).length >= cells.length * SURE;
const like = (test) => (cell) => typeof cell === "string" && test.test(cell);
const asNumber = (cell) => (typeof cell === "string" ? (LEADING_ZERO.test(cell) ? null : numberIn(cell)) : typeof cell === "number" ? cell : null);

const coded = (title) => /^(ma|so)( |$)/.test(plain(title).trim());
export const isOrder = (title) => ORDER.has(plain(title).trim());

function guessedText(title, cells, naming) {
  const texts = cells.map((cell) => String(cell).trim());
  const longest = Math.max(...texts.map((text) => text.length));
  if (longest > SHORT || texts.some((text) => text.includes("\n"))) {
    return { type: "long_text", ...(longest > LONG ? { max_length: longest } : {}) };
  }
  if (texts.every((text) => EMAIL.test(text))) {
    return { type: "text", format: "email" };
  }
  if (/ (dien thoai|sdt) /.test(title) && texts.every((text) => PHONE.test(text))) {
    return { type: "text", format: "phone" };
  }
  const kinds = new Set(texts);
  if (!naming && kinds.size <= MOST_CHOICES && texts.length >= kinds.size * EACH_CHOICE && [...kinds].every((text) => text.length <= LONGEST_CHOICE)) {
    return { type: "choice" };
  }
  return { type: "text", ...(/ ma /.test(title) && kinds.size === texts.length ? { unique: true } : {}) };
}

export function guessed(name, cells, naming = false) {
  const title = ` ${plain(name).replace(/[^a-z0-9]+/g, " ").trim()} `;
  if (cells.length === 0) {
    return { type: "text" };
  }
  const numbers = CODED.test(title) ? [] : cells.map(asNumber).filter((number) => number !== null);
  if (numbers.length > 0 && numbers.length >= cells.length * SURE) {
    return { type: numbers.every(Number.isSafeInteger) ? "integer" : "number" };
  }
  if (cells.every((cell) => typeof cell === "boolean" || YES_NO.has(plain(String(cell)).trim()))) {
    return { type: "boolean" };
  }
  const [found] = MOMENTS.find(([, test]) => mostly(cells, like(test))) ?? [];
  return found ? { type: found } : guessedText(title, cells, naming);
}

export function choicesIn(cells) {
  const found = new Map();
  for (const cell of cells) {
    const title = String(cell).normalize("NFC").trim();
    const key = title.toLowerCase();
    found.set(key, found.get(key) ?? title);
  }
  return [...found.values()].slice(0, MOST_KEPT);
}

export function columnsIn(titles, rows, limit) {
  const columns = titles.map((name, at) => {
    const cells = rows.map((row) => row[at]).filter((cell) => cell !== null && cell !== undefined);
    const order = isOrder(name);
    return { at, title: name || `Cột ${at + 1}`, cells, first: cells[0], used: !order && (name !== "" || cells.length > 0) && at < limit };
  });
  const texts = columns.filter((column) => column.used && guessed(column.title, column.cells, true).type === "text");
  const naming = texts.find((column) => !coded(column.title)) ?? texts[0];
  return columns.map((column) => ({
    ...column,
    ...guessed(column.title, column.cells, column === naming),
    ...(column === naming ? { naming: true, required: column.cells.length === rows.length } : {}),
  }));
}
