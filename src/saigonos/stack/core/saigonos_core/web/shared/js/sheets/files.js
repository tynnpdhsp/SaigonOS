// SPDX-License-Identifier: Apache-2.0
import { readCsv, writeCsv } from "./csv.js";
import { readXlsx, writeXlsx } from "./xlsx.js";

const NOTHING = "File không có dòng dữ liệu nào.";

export function save(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function saveSheet(title, columns, rows, format = "xlsx") {
  const blob = format === "csv" ? writeCsv(columns, rows) : await writeXlsx(title, columns, rows);
  save(blob, `${title}.${format}`);
}

export async function readSheets(file) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const sheets = file.name.toLowerCase().endsWith(".csv") || file.name.toLowerCase().endsWith(".txt") ? readCsv(bytes) : await readXlsx(bytes);
  const filled = sheets.map(({ name, rows }) => tidy(name, rows)).filter(({ rows }) => rows.length > 0);
  if (filled.length === 0) {
    throw new Error(NOTHING);
  }
  return filled;
}

function tidy(name, rows) {
  const blank = (row) => row.every((cell) => cell === null || cell === undefined);
  const several = rows.findIndex((row) => row.filter((cell) => cell !== null && cell !== undefined).length > 1);
  const start = several < 0 ? rows.findIndex((row) => !blank(row)) : several;
  const [head = [], ...rest] = start < 0 ? [] : rows.slice(start);
  const width = Math.max(head.length, ...rest.map((row) => row.length), 0);
  const titles = Array.from({ length: width }, (_, index) => (head[index] === null || head[index] === undefined ? "" : String(head[index]).trim()));
  const lines = rest.map((cells, index) => ({ line: start + index + 2, cells })).filter(({ cells }) => !blank(cells));
  return { name, titles, rows: lines };
}
