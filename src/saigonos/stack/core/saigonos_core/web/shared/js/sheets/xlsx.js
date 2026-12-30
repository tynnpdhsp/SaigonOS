// SPDX-License-Identifier: Apache-2.0
import { encoded, tokens } from "./xml.js";
import { SheetError, unzip, zip } from "./zip.js";

const DAY = 86_400_000;
const EPOCH = Date.UTC(1899, 11, 30);
const EPOCH_1904 = Date.UTC(1904, 0, 1);
const DATE_FORMATS = new Set([14, 15, 16, 17, 18, 19, 20, 21, 22, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 45, 46, 47, 50, 51, 52, 53, 54, 55, 56, 57, 58]);
const MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
const LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const PACKAGE = "http://schemas.openxmlformats.org/package/2006";
const TYPES = "application/vnd.openxmlformats-officedocument.spreadsheetml";
const STYLE = { plain: 0, head: 1, date: 2, datetime: 3, time: 4, number: 5, decimal: 6 };
const FILE_TYPE = `${TYPES}.sheet`;

function columnOf(place) {
  let column = 0;
  for (const letter of place.match(/^[A-Z]+/)?.[0] ?? "A") {
    column = column * 26 + letter.charCodeAt(0) - 64;
  }
  return column - 1;
}

function letters(index) {
  let text = "";
  for (let left = index + 1; left > 0; left = Math.floor((left - 1) / 26)) {
    text = String.fromCharCode(65 + ((left - 1) % 26)) + text;
  }
  return text;
}

function dateLike(format) {
  return /[dmyhs]/i.test(format.replace(/"[^"]*"|\\.|\[[^\]]*\]/g, "")) && !/^general$/i.test(format);
}

function dated(serial, epoch) {
  const at = new Date(Math.round((epoch + serial * DAY) / 1000) * 1000).toISOString();
  if (serial < 1) {
    return at.slice(11, 16);
  }
  return Number.isInteger(serial) ? at.slice(0, 10) : at.slice(0, 16);
}

function sharedTexts(xml) {
  const found = [];
  let skipping = 0;
  let writing = false;
  for (const token of tokens(xml ?? "")) {
    if (token.open === "si") {
      found.push("");
    } else if (token.open === "rPh" || token.close === "rPh") {
      skipping += token.open ? 1 : -1;
    } else if (token.open === "t" || token.close === "t") {
      writing = Boolean(token.open) && skipping === 0;
    } else if (token.text !== undefined && writing) {
      found[found.length - 1] += token.text;
    }
  }
  return found;
}

function dateStyles(xml) {
  const custom = new Set();
  const found = [];
  let inside = false;
  for (const { open, close, attributes } of tokens(xml ?? "")) {
    if (open === "numFmt" && dateLike(attributes.formatCode ?? "")) {
      custom.add(Number(attributes.numFmtId));
    } else if (open === "cellXfs" || close === "cellXfs") {
      inside = Boolean(open);
    } else if (open === "xf" && inside) {
      const id = Number(attributes.numFmtId ?? 0);
      found.push(DATE_FORMATS.has(id) || custom.has(id));
    }
  }
  return found;
}

function cellValue({ type, style, text }, book) {
  if (text === "") {
    return null;
  }
  if (type === "s") {
    return book.texts[Number(text)]?.trim() || null;
  }
  if (type === "b") {
    return text === "1";
  }
  if (type === "inlineStr" || type === "str") {
    return text.trim() || null;
  }
  if (type === "e") {
    return null;
  }
  if (type === "d") {
    return text.slice(0, 16).replace(/T00:00$/, "");
  }
  return book.dates[style] ? dated(Number(text), book.epoch) : Number(text);
}

function rowsIn(xml, book) {
  const rows = [];
  let cell = null;
  let column = -1;
  let writing = false;
  for (const { open, close, text, attributes } of tokens(xml)) {
    if (open === "row") {
      const place = Number(attributes.r ?? rows.length + 1) - 1;
      while (rows.length <= place) {
        rows.push([]);
      }
      column = -1;
    } else if (open === "c") {
      column = attributes.r ? columnOf(attributes.r) : column + 1;
      cell = { type: attributes.t, style: Number(attributes.s ?? 0), text: "" };
    } else if (open === "v" || open === "t") {
      writing = cell !== null;
    } else if (close === "v" || close === "t") {
      writing = false;
    } else if (text !== undefined && writing) {
      cell.text += text;
    } else if (close === "c") {
      const row = rows.at(-1);
      while (row.length < column) {
        row.push(null);
      }
      row[column] = cellValue(cell, book);
      cell = null;
    }
  }
  return rows;
}

export async function readXlsx(bytes) {
  const read = await unzip(bytes);
  const [workbook, links] = [await read("xl/workbook.xml"), await read("xl/_rels/workbook.xml.rels")];
  if (!workbook || !links) {
    throw new SheetError("File không đúng định dạng Excel .xlsx.");
  }
  const targets = Object.fromEntries([...tokens(links)].filter(({ open }) => open === "Relationship").map(({ attributes }) => [attributes.Id, attributes.Target]));
  const named = [...tokens(workbook)];
  const old = named.some(({ open, attributes }) => open === "workbookPr" && ["1", "true"].includes(attributes.date1904));
  const book = { texts: sharedTexts(await read("xl/sharedStrings.xml")), dates: dateStyles(await read("xl/styles.xml")), epoch: old ? EPOCH_1904 : EPOCH };
  const sheets = [];
  for (const { attributes } of named.filter(({ open }) => open === "sheet")) {
    const target = targets[attributes.id] ?? "";
    const xml = await read(target.startsWith("/") ? target.slice(1) : `xl/${target}`);
    if (xml && attributes.state !== "hidden" && attributes.state !== "veryHidden") {
      sheets.push({ name: attributes.name, rows: rowsIn(xml, book) });
    }
  }
  return sheets;
}

function serial(text) {
  const [day, time = "00:00"] = text.includes("T") ? text.split("T") : text.includes("-") ? [text] : ["1899-12-30", text];
  const [hour, minute] = time.split(":").map(Number);
  return (Date.parse(`${day}T00:00:00Z`) - EPOCH) / DAY + (hour * 60 + minute) / 1440;
}

function cellXml(value, kind, place) {
  if (value === null || value === undefined) {
    return "";
  }
  if (kind === "number" || kind === "plain") {
    const style = kind === "number" && !Number.isInteger(value) ? "decimal" : kind;
    return `<c r="${place}" s="${STYLE[style]}"><v>${value}</v></c>`;
  }
  if (kind === "date" || kind === "datetime" || kind === "time") {
    return `<c r="${place}" s="${STYLE[kind]}"><v>${serial(value)}</v></c>`;
  }
  return `<c r="${place}" t="inlineStr"${kind === "head" ? ` s="${STYLE.head}"` : ""}><is><t xml:space="preserve">${encoded(String(value))}</t></is></c>`;
}

export function writeXlsx(name, columns, rows) {
  const line = (cells, index) => `<row r="${index + 1}">${cells.join("")}</row>`;
  const head = line(columns.map(({ title }, column) => cellXml(title, "head", `${letters(column)}1`)), 0);
  const body = rows.map((row, index) => line(columns.map(({ kind }, column) => cellXml(row[column], kind, `${letters(column)}${index + 2}`)), index + 1));
  const widths = columns.map(({ width = 18 }, index) => `<col min="${index + 1}" max="${index + 1}" width="${width}" customWidth="1"/>`);
  const start = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
  const title = encoded(name.replace(/[\\/?*[\]:]/g, " ").slice(0, 31).trim() || "Dữ liệu");
  return zip({
    "[Content_Types].xml": `${start}<Types xmlns="${PACKAGE}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="${TYPES}.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="${TYPES}.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="${TYPES}.styles+xml"/></Types>`,
    "_rels/.rels": `${start}<Relationships xmlns="${PACKAGE}/relationships"><Relationship Id="rId1" Type="${LINKS}/officeDocument" Target="xl/workbook.xml"/></Relationships>`,
    "xl/workbook.xml": `${start}<workbook xmlns="${MAIN}" xmlns:r="${LINKS}"><sheets><sheet name="${title}" sheetId="1" r:id="rId1"/></sheets></workbook>`,
    "xl/_rels/workbook.xml.rels": `${start}<Relationships xmlns="${PACKAGE}/relationships"><Relationship Id="rId1" Type="${LINKS}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="${LINKS}/styles" Target="styles.xml"/></Relationships>`,
    "xl/styles.xml": `${start}<styleSheet xmlns="${MAIN}"><numFmts count="3"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="dd/mm/yyyy\\ hh:mm"/><numFmt numFmtId="166" formatCode="#,##0.######"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="7"><xf numFmtId="0" fontId="0"/><xf numFmtId="0" fontId="1" applyFont="1"/><xf numFmtId="164" applyNumberFormat="1"/><xf numFmtId="165" applyNumberFormat="1"/><xf numFmtId="20" applyNumberFormat="1"/><xf numFmtId="3" applyNumberFormat="1"/><xf numFmtId="166" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`,
    "xl/worksheets/sheet1.xml": `${start}<worksheet xmlns="${MAIN}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${widths.join("")}</cols><sheetData>${head}${body.join("")}</sheetData></worksheet>`,
  }).then((blob) => new Blob([blob], { type: FILE_TYPE }));
}
