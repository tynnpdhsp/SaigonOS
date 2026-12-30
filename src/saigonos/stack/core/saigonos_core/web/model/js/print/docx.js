// SPDX-License-Identifier: Apache-2.0
import { encoded } from "../../../shared/js/sheets/xml.js";
import { zip } from "../../../shared/js/sheets/zip.js";
import { ORDER } from "./fill.js";
import { isAside, MOTTO, NATION } from "./sheet.js";

const MAIN = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
const LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
const PACKAGE = "http://schemas.openxmlformats.org/package/2006";
const TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const START = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
const FONT = "Times New Roman";
// Khổ A4 và lề theo Nghị định 30/2020/NĐ-CP, đơn vị là 1/20 point
const PAPER = { long: 16838, short: 11906, top: 1134, bottom: 1134, left: 1701, right: 851 };
const INDENT = 567;
const ALIGNS = { left: "left", center: "center", right: "right", justify: "both" };
const LETTER = 0.5;

const run = (text, { bold = false, italic = false, caps = false, size = 14 } = {}) =>
  `<w:r><w:rPr>${bold ? "<w:b/>" : ""}${italic ? "<w:i/>" : ""}${caps ? "<w:caps/>" : ""}<w:sz w:val="${size * 2}"/><w:szCs w:val="${size * 2}"/></w:rPr><w:t xml:space="preserve">${encoded(text)}</w:t></w:r>`;

function paragraph(content, { align = "center", before = 0, after = 0, first = 0, side = 0, line = false, keep = false } = {}) {
  const edge = line ? '<w:pBdr><w:top w:val="single" w:sz="6" w:space="0" w:color="000000"/></w:pBdr>' : "";
  const indent = first || side ? `<w:ind w:left="${side}" w:right="${side}" w:firstLine="${first}"/>` : "";
  const exact = line ? ' w:line="40" w:lineRule="exact"' : "";
  const mark = line ? '<w:rPr><w:sz w:val="2"/></w:rPr>' : "";
  return `<w:p><w:pPr>${keep ? "<w:keepNext/>" : ""}${edge}<w:spacing w:before="${before * 20}" w:after="${after * 20}"${exact}/>${indent}<w:jc w:val="${ALIGNS[align]}"/>${mark}</w:pPr>${content}</w:p>`;
}

// Đường kẻ dưới một dòng chữ, dài bằng một phần của dòng đó
function rule(text, size, width, part) {
  const length = Math.min(width, Math.round(text.length * size * LETTER * 20 * part));
  return paragraph("", { side: Math.round((width - length) / 2), line: true, before: 3 });
}

const cell = (width, content, more = "") => `<w:tc><w:tcPr><w:tcW w:w="${width}" w:type="dxa"/>${more}</w:tcPr>${content}</w:tc>`;

function table(widths, rows, { lined = false, head = false } = {}) {
  const edges = ["top", "left", "bottom", "right", "insideH", "insideV"].map((side) => `<w:${side} w:val="${lined ? "single" : "nil"}"${lined ? ' w:sz="4" w:space="0" w:color="000000"' : ""}/>`).join("");
  const line = (cells, index) => `<w:tr><w:trPr><w:cantSplit/>${head && index === 0 ? "<w:tblHeader/>" : ""}</w:trPr>${cells.map((content, place) => cell(widths[place], content, lined ? '<w:vAlign w:val="center"/>' : "")).join("")}</w:tr>`;
  const total = widths.reduce((sum, width) => sum + width, 0);
  return `<w:tbl><w:tblPr><w:tblW w:w="${total}" w:type="dxa"/><w:tblBorders>${edges}</w:tblBorders><w:tblLayout w:type="fixed"/><w:tblCellMar><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>${widths.map((width) => `<w:gridCol w:w="${width}"/>`).join("")}</w:tblGrid>${rows.map(line).join("")}</w:tbl>`;
}

const nation = (width) => [paragraph(run(NATION, { bold: true, size: 12 })), paragraph(run(MOTTO, { bold: true, size: 13 })), rule(MOTTO, 13, width, 1)].join("");
const dayLine = (date, align) => (date ? paragraph(run(date, { italic: true, size: 13 }), { align, before: 6 }) : "");

// Cột rộng theo chữ dài nhất nhưng không quá chênh nhau
function widthsFor({ headers, rows, widths }, width) {
  const weights = widths ?? headers.map((title, index) => Math.min(40, Math.max(title === ORDER ? 5 : 10, title.length, ...rows.map((row) => row[index].length))));
  const total = weights.reduce((sum, weight) => sum + weight, 0);
  return weights.map((weight) => Math.floor((weight / total) * width));
}

const DRAWN = {
  head({ over, agency, number, date }, width) {
    if (!agency) {
      return nation(width) + dayLine(date, "right");
    }
    const [left, right] = [Math.round(width * 0.42), Math.round(width * 0.58)];
    const first = [over ? paragraph(run(over, { caps: true, size: 12 })) : "", paragraph(run(agency, { bold: true, caps: true, size: 12 })), rule(agency, 12, left - 160, 0.4), number ? paragraph(run(number, { size: 13 }), { before: 6 }) : ""].join("");
    return table([left, right], [[first, nation(right - 160) + dayLine(date, "center")]]);
  },
  title({ text, sub }, width) {
    const lines = [...text.split("\n"), ...(sub ? [sub] : [])];
    const drawn = lines.map((line, index) => paragraph(run(line, { bold: !sub || !isAside(line) }), { before: index === 0 ? 18 : 0, keep: true }));
    return drawn.join("") + rule(lines.at(-1), 14, width, 0.35) + paragraph(run("", { size: 6 }));
  },
  text: ({ lines, align, bold, italic }) => lines.map((line) => paragraph(run(line, { bold, italic }), { align, after: 6, first: align === "justify" ? INDENT : 0 })).join(""),
  table(block, width) {
    const head = block.headers.map((title) => paragraph(run(title, { bold: true, size: 13 })));
    const rows = block.rows.map((row) => row.map((text, index) => paragraph(run(text, { size: 13 }), { align: block.aligns[index] })));
    return table(widthsFor(block, width), [head, ...rows], { lined: true, head: true }) + paragraph("", { after: 4 });
  },
  signs({ receivers, signs }, width) {
    const count = signs.length + (receivers.length > 0 ? 1 : 0);
    const each = Math.floor(width / count);
    const list = receivers.length > 0 ? [paragraph(run("Nơi nhận:", { bold: true, italic: true, size: 12 }), { align: "left" }) + receivers.map((line) => paragraph(run(`- ${line}`, { size: 11 }), { align: "left" })).join("")] : [];
    const cells = signs.map(({ title, note, name }) => paragraph(run(title, { bold: true, size: 13 })) + (note ? paragraph(run(note, { italic: true, size: 13 })) : "") + paragraph(run(name, { bold: true, size: 14 }), { before: 60 }));
    return paragraph("", { after: 4 }) + table(Array(count).fill(each), [[...list, ...cells]]);
  },
};

export function documentXml({ landscape, blocks }) {
  const [wide, high] = landscape ? [PAPER.long, PAPER.short] : [PAPER.short, PAPER.long];
  const width = wide - PAPER.left - PAPER.right;
  const body = blocks.map((block) => DRAWN[block.kind](block, width)).join("");
  const page = `<w:sectPr><w:pgSz w:w="${wide}" w:h="${high}"${landscape ? ' w:orient="landscape"' : ""}/><w:pgMar w:top="${PAPER.top}" w:right="${PAPER.right}" w:bottom="${PAPER.bottom}" w:left="${PAPER.left}" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>`;
  return `${START}<w:document xmlns:w="${MAIN}"><w:body>${body}${paragraph("")}${page}</w:body></w:document>`;
}

export async function writeDocx(content) {
  const fonts = `<w:rFonts w:ascii="${FONT}" w:hAnsi="${FONT}" w:cs="${FONT}" w:eastAsia="${FONT}"/>`;
  const file = await zip({
    "[Content_Types].xml": `${START}<Types xmlns="${PACKAGE}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="${TYPE}.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/></Types>`,
    "_rels/.rels": `${START}<Relationships xmlns="${PACKAGE}/relationships"><Relationship Id="rId1" Type="${LINKS}/officeDocument" Target="word/document.xml"/></Relationships>`,
    "word/_rels/document.xml.rels": `${START}<Relationships xmlns="${PACKAGE}/relationships"><Relationship Id="rId1" Type="${LINKS}/styles" Target="styles.xml"/></Relationships>`,
    "word/styles.xml": `${START}<w:styles xmlns:w="${MAIN}"><w:docDefaults><w:rPrDefault><w:rPr>${fonts}<w:sz w:val="28"/><w:szCs w:val="28"/><w:lang w:val="vi-VN"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="0" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style></w:styles>`,
    "word/document.xml": documentXml(content),
  });
  return new Blob([file], { type: TYPE });
}
