// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { filePicker } from "../../../shared/js/components/filepicker.js";
import { selectInput } from "../../../shared/js/components/labeled.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { table } from "../../../shared/js/components/table.js";
import { readSheets, saveSheet } from "../../../shared/js/sheets/files.js";
import { importRows, readColumns } from "../services/sheets.js";
import { importable, matched, rowFrom } from "../utils/cells.js";
import { dayText } from "../utils/days.js";
import { explained } from "../utils/errors.js";
import { inner } from "../utils/model.js";
import { numberText } from "../utils/numbers.js";

const MOST = 5000;
const SHOWN = 10;
const SKIP = { value: "", title: "Không nhập" };
const NOT_ALLOWED = "Tài khoản không có quyền thêm dữ liệu.";
const ISO = /^\d{4}-\d{2}-\d{2}/;

function sampleText(cell, plain) {
  if (cell === null || cell === undefined) {
    return "";
  }
  if (typeof cell === "number") {
    return numberText(cell, plain);
  }
  if (typeof cell === "boolean") {
    return cell ? "Có" : "Không";
  }
  return ISO.test(cell) ? `${dayText(cell.slice(0, 10))}${cell.slice(10).replace("T", " ")}` : cell;
}

export async function importPage({ model, entity, signal, go }) {
  if (!entity.can("create") || entity.parts.length > 0) {
    throw new Error(NOT_ALLOWED);
  }
  const fields = importable(entity);
  const name = inner(entity.title);
  const problem = h("div");
  const steps = h("div");
  const chosen = h("p", { class: "muted", role: "status" });
  const opener = filePicker("file-nhap", "Chọn file", ([file]) => read(file).catch(fail), { accept: ".xlsx,.csv" });

  function fail(error) {
    if (error.name !== "AbortError") {
      problem.replaceChildren(notice("error", error.message));
    }
  }

  function template() {
    const columns = fields.map((field) => ({ title: field.title, kind: "text", width: 24 }));
    saveSheet(`Mẫu nhập ${name}`, columns, []).catch(fail);
  }

  async function read(file) {
    problem.replaceChildren();
    steps.replaceChildren();
    chosen.textContent = file.name;
    choose(await readSheets(file), 0);
  }

  function choose(sheets, index) {
    const sheet = sheets[index];
    if (sheet.rows.length > MOST) {
      fail(new Error(`File có ${numberText(sheet.rows.length)} dòng. Mỗi lần nhập tối đa ${numberText(MOST)} dòng, hãy chia file thành nhiều phần.`));
      return;
    }
    const places = matched(fields, sheet.titles);
    const result = h("div");
    const columns = [SKIP, ...sheet.titles.map((title, at) => ({ value: String(at), title: title || `Cột ${at + 1}` }))];
    const example = (field, at) => (at === null ? "" : sampleText(sheet.rows.find(({ cells }) => cells[at] !== null && cells[at] !== undefined)?.cells[at], field.plain));
    const lines = fields.map((field, place) => {
      const shown = h("td", { class: "muted wrap" }, example(field, places[place]));
      const pick = selectInput(`cot-${field.name}`, places[place] === null ? "" : String(places[place]), columns, (value) => {
        places[place] = value === "" ? null : Number(value);
        shown.textContent = example(field, places[place]);
        check().catch(fail);
      }, { "aria-label": `Cột cho ${field.title}` });
      return h("tr", {}, h("td", {}, field.title, field.required ? h("span", { class: "needed" }, " *") : null), h("td", {}, pick), shown);
    });

    let turn = 0;
    async function check() {
      turn += 1;
      const mine = turn;
      const known = await readColumns(model, entity, fields, places, signal);
      if (mine !== turn) {
        return;
      }
      const rows = sheet.rows.map(({ line, cells }) => ({ line, cells, ...rowFrom(known, cells) }));
      review(sheet, rows, result);
    }

    steps.replaceChildren(
      panel("Ghép cột của file với trường", [
        sheets.length > 1
          ? h("div", { class: "sheet-choice" }, h("label", { for: "trang-tinh" }, "Trang tính"), selectInput("trang-tinh", String(index), sheets.map((item, at) => ({ value: String(at), title: item.name })), (value) => choose(sheets, Number(value))))
          : null,
        table([["Trường"], ["Cột trong file"], ["Giá trị đầu tiên"]], lines, ""),
      ], { flush: true }),
      result,
    );
    check().catch(fail);
  }

  function review(sheet, rows, place) {
    const good = rows.filter(({ problems }) => problems.length === 0);
    const bad = rows.filter(({ problems }) => problems.length > 0);
    const progress = h("p", { class: "muted", role: "status", hidden: true });
    const start = button(`Nhập ${numberText(good.length)} dòng`, () => run().catch(fail), { disabled: good.length === 0 });

    async function run() {
      problem.replaceChildren();
      start.disabled = true;
      progress.hidden = false;
      progress.textContent = "Đang nhập…";
      const { done, refused } = await importRows(entity, good, (count) => (progress.textContent = `Đang nhập ${numberText(count)} trong ${numberText(good.length)} dòng…`));
      const left = [...bad, ...refused.map(({ error, ...row }) => ({ ...row, problems: [explained(error, model, entity).text] }))];
      finish(sheet, done, left.toSorted((first, second) => first.line - second.line));
    }

    place.replaceChildren(
      panel("Kiểm tra trước khi nhập", [
        h("p", { class: "lead" }, bad.length === 0 ? `Cả ${numberText(good.length)} dòng đều nhập được.` : `${numberText(good.length)} dòng nhập được. ${numberText(bad.length)} dòng còn lỗi sẽ được bỏ qua.`),
        bad.length > 0 ? problemList(bad) : null,
        h("div", { class: "actions import-actions" }, start, progress),
      ]),
    );
  }

  function problemList(rows) {
    return [
      h("ul", { class: "import-problems" }, rows.slice(0, SHOWN).map(({ line, problems }) => h("li", {}, h("strong", {}, `Dòng ${line}. `), `${problems.join(". ")}.`.replace(/\.\.$/, ".")))),
      rows.length > SHOWN ? h("p", { class: "muted" }, `Và ${numberText(rows.length - SHOWN)} dòng khác.`) : null,
    ];
  }

  function finish(sheet, done, left) {
    const titles = [...sheet.titles.map((title, at) => title || `Cột ${at + 1}`), "Lý do chưa nhập"];
    const columns = titles.map((title) => ({ title, kind: "text", width: 24 }));
    const rest = () => saveSheet(`${entity.title} chưa nhập`, columns, left.map(({ cells, problems }) => [...sheet.titles.map((_, at) => sampleText(cells[at], true) || null), problems.join(". ")])).catch(fail);
    chosen.textContent = "";
    steps.replaceChildren(
      panel("Kết quả", [
        notice(done > 0 ? "success" : "warning", `Đã nhập ${numberText(done)} dòng.`),
        left.length > 0 ? h("p", { class: "lead" }, `${numberText(left.length)} dòng chưa nhập được:`) : null,
        left.length > 0 ? problemList(left) : null,
        h(
          "div",
          { class: "actions import-actions" },
          button("Xem danh sách", () => go(entity.path())),
          left.length > 0 ? button("Tải các dòng chưa nhập", rest, { kind: "secondary" }) : null,
        ),
      ]),
    );
  }

  return {
    title: `Nhập ${name} từ Excel`,
    back: [entity.path(), entity.title],
    content: [
      problem,
      panel("Chọn file", [
        h("p", { class: "lead" }, `Chọn file .xlsx hoặc .csv có dòng đầu là tên cột. Mỗi lần nhập tối đa ${numberText(MOST)} dòng.`),
        h("div", { class: "actions" }, opener.node, button("Tải file mẫu", template, { kind: "secondary" })),
        chosen,
      ]),
      steps,
    ],
  };
}
