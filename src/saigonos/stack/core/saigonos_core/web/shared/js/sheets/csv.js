// SPDX-License-Identifier: Apache-2.0
const MARKS = [",", ";", "\t"];
const BOM = "\ufeff";

function decodedText(bytes) {
  if (bytes[0] === 0xff && bytes[1] === 0xfe) {
    return new TextDecoder("utf-16le").decode(bytes);
  }
  return new TextDecoder("utf-8").decode(bytes);
}

export function readCsv(bytes) {
  const text = decodedText(bytes).replace(BOM, "");
  const [first] = text.split(/\r?\n/, 1);
  const mark = MARKS.toSorted((one, two) => first.split(two).length - first.split(one).length)[0];
  const rows = [];
  let row = [];
  let cell = "";
  let quoted = false;
  const end = () => {
    row.push(cell.trim() || null);
    cell = "";
  };
  for (let at = 0; at < text.length; at += 1) {
    const letter = text[at];
    if (quoted) {
      if (letter === '"' && text[at + 1] === '"') {
        cell += '"';
        at += 1;
      } else if (letter === '"') {
        quoted = false;
      } else {
        cell += letter;
      }
    } else if (letter === '"' && cell.trim() === "") {
      quoted = true;
      cell = "";
    } else if (letter === mark) {
      end();
    } else if (letter === "\n") {
      end();
      rows.push(row);
      row = [];
    } else if (letter !== "\r") {
      cell += letter;
    }
  }
  if (cell !== "" || row.length > 0) {
    end();
    rows.push(row);
  }
  return [{ name: "", rows }];
}

const quoted = (value) => (/[",;\n\r]/.test(value) ? `"${value.replaceAll('"', '""')}"` : value);

export function writeCsv(columns, rows) {
  const lines = [columns.map(({ title }) => title), ...rows].map((row) => row.map((value) => quoted(value === null || value === undefined ? "" : String(value))).join(","));
  return new Blob([BOM, lines.join("\r\n"), "\r\n"], { type: "text/csv;charset=utf-8" });
}
