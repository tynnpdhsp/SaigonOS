// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { save } from "../../../shared/js/sheets/files.js";
import { readerOf } from "../components/flow.js";
import { writeDocx } from "../print/docx.js";
import { documentOf } from "../print/fill.js";
import { sheetOf } from "../print/sheet.js";
import { linesOf, rowOf, stepsOf } from "../services/rows.js";
import { allHold } from "../utils/conditions.js";

export const printsFor = (entity, row) => entity.prints.filter((print) => allHold(print.when, readerOf(entity, row)));

export async function printPage({ model, entity, id, print: name, signal }) {
  const row = await rowOf(model, entity, id, signal);
  const print = printsFor(entity, row).find((item) => item.name === name);
  if (!print) {
    throw new Error("Mẫu in này chưa dùng được cho dữ liệu đang xem.");
  }
  const tables = [...new Set(print.blocks.map((block) => block.table).filter(Boolean))];
  const [parts, steps] = await Promise.all([Promise.all(tables.map(async (table) => [table, await linesOf(model, model.entity(table), id, signal)])), entity.flow ? stepsOf(entity, id, signal) : []]);
  const content = documentOf(model, entity, row, print, { lines: Object.fromEntries(parts), steps });
  const label = `${print.title} - ${entity.nameOf(row)}`;
  const word = async () => save(await writeDocx(content), `${label.replace(/[\\/:*?"<>|]/g, " ")}.docx`);
  return {
    title: label,
    back: [entity.path(id), entity.nameOf(row)],
    tools: [button("Tải file Word", word, { kind: "secondary" }), button("In hoặc lưu PDF", () => window.print())],
    content: [h("div", { class: "sheet-area" }, sheetOf(content))],
  };
}
