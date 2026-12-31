// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { filePicker } from "../../../shared/js/components/filepicker.js";
import { labeled, selectInput } from "../../../shared/js/components/labeled.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { table } from "../../../shared/js/components/table.js";
import { ApiError } from "../../../shared/js/services/api.js";
import { readSheets, saveSheet } from "../../../shared/js/sheets/files.js";
import { cellShown } from "../../../shared/js/sheets/rows.js";
import { numberText } from "../../../shared/js/utils/numbers.js";
import { explained } from "../../../shared/js/utils/errors.js";
import { inner, paired } from "../../../shared/js/utils/names.js";
import { currentSheet, importRows, readTargets, rowsByKey } from "../services/sheets.js";
import { groupsOf, itemFrom, keysOf, keyValueOf, matchedTargets, mayImport, targetsOf } from "../utils/sheetplan.js";

const MOST = 5000;
const SHOWN = 10;
const WAY = "cach-nhap";
const SKIP = { value: "", title: "Không nhập" };
const ONLY_NEW = { value: "", title: "Chỉ thêm dòng mới" };
const NOT_ALLOWED = "Tài khoản không có quyền thêm hoặc sửa dữ liệu.";
const NOT_YOURS = "tài khoản không có quyền sửa dòng này";
const NO_NEW = "tài khoản không có quyền thêm dòng mới";

const counted = (count) => `${numberText(count)} dòng`;
const listed = (parts) => (parts.length > 1 ? `${parts.slice(0, -1).join(", ")} và ${parts.at(-1)}` : parts[0]);

export async function importPage({ model, entity, signal, go }) {
  if (!mayImport(entity)) {
    throw new Error(NOT_ALLOWED);
  }
  const targets = targetsOf(entity);
  const keys = keysOf(entity);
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
    const columns = targets.filter(({ field }) => field.type !== "code").map(({ title }) => ({ title, kind: "text", width: 24 }));
    saveSheet(`Mẫu nhập ${name}`, columns, []).catch(fail);
  }

  async function current({ target }) {
    target.disabled = true;
    try {
      const { columns, rows } = await currentSheet(model, entity, MOST, signal);
      await saveSheet(entity.title, columns, rows);
    } catch (error) {
      fail(error);
    } finally {
      target.disabled = false;
    }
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
      fail(new Error(`File có ${counted(sheet.rows.length)}. Mỗi lần nhập tối đa ${counted(MOST)}, hãy chia file thành nhiều phần.`));
      return;
    }
    const places = matchedTargets(targets, sheet.titles);
    const placeOf = (key) => places[targets.findIndex(({ part, field }) => part === null && field.name === key)] ?? null;
    // File có cột mã tự tăng thường là dữ liệu tải về từ ứng dụng, nên mặc định là cập nhật để không thêm trùng
    const known = keys.filter((field) => placeOf(field.name) !== null);
    let key = (known.find((field) => field.type === "code") ?? (entity.can("create") ? null : known[0]))?.name ?? null;
    const result = h("div");
    const way = h("div", { class: "import-way" });
    const columns = [SKIP, ...sheet.titles.map((title, at) => ({ value: String(at), title: title || `Cột ${at + 1}` }))];
    const example = (field, at) => (at === null ? "" : paired(cellShown(sheet.rows.find(({ cells }) => cells[at] !== null && cells[at] !== undefined)?.cells[at], field.plain)));
    const lines = targets.map(({ field, title }, place) => {
      const shown = h("td", { class: "muted wrap sample" }, example(field, places[place]));
      const pick = selectInput(`cot-${place}`, places[place] === null ? "" : String(places[place]), columns, (value) => {
        places[place] = value === "" ? null : Number(value);
        shown.textContent = example(field, places[place]);
        drawWay();
        check().catch(fail);
      }, { "aria-label": `Cột cho ${title}` });
      return h("tr", {}, h("td", {}, title, field.required ? h("span", { class: "needed" }, " *") : null), h("td", {}, pick), shown);
    });

    // Chỉ chọn được trường không trùng đã ghép với một cột của file
    function drawWay() {
      const usable = keys.filter((field) => placeOf(field.name) !== null);
      if (key !== null && !usable.some((field) => field.name === key)) {
        key = null;
      }
      const ways = [...(entity.can("create") || usable.length === 0 ? [ONLY_NEW] : []), ...usable.map((field) => ({ value: field.name, title: `Cập nhật dòng có cùng ${inner(field.title)}` }))];
      const hint = key === null ? null : `Ô trống giữ nguyên giá trị đang có.${entity.parts.length > 0 ? ` Các ${listed(entity.lines.map((part) => inner(part.title)))} trong file thay cho những dòng đang có.` : ""}`;
      const input = selectInput(WAY, key ?? "", ways, (value) => {
        key = value || null;
        drawWay();
        check().catch(fail);
      });
      way.replaceChildren(...(keys.length > 0 ? [labeled(WAY, "Với dòng đã có trong ứng dụng", input, { hint })] : []));
    }

    let turn = 0;
    async function check() {
      turn += 1;
      const mine = turn;
      const readers = await readTargets(model, targets, places, signal);
      const groups = groupsOf(sheet.rows, targets, places, key);
      const place = targets.findIndex(({ part, field }) => part === null && field.name === key);
      const values = groups.map(({ cells }) => (key === null ? { value: null } : keyValueOf(targets[place], cells[places[place]], readers[place].known)));
      const known = key === null ? new Map() : await rowsByKey(model, entity, key, values.map(({ value }) => value).filter((value) => value !== null), signal);
      if (mine !== turn) {
        return;
      }
      const seen = new Map();
      const rows = groups.map((group, index) => {
        const { value, problem: wrong } = values[index];
        const row = value === null ? null : (known.get(String(value)) ?? null);
        const { item, problems } = itemFrom(group, readers, { key, value, row });
        const field = targets[place]?.field;
        const reasons = [
          wrong,
          value !== null && seen.has(String(value)) ? `${field.title}: trùng với dòng ${seen.get(String(value))}` : null,
          value !== null && !row && field.type === "code" ? `${field.title}: không tìm thấy "${value}"` : null,
          row && !entity.can("update", row) ? NOT_YOURS : null,
          !row && !entity.can("create") ? NO_NEW : null,
        ].filter(Boolean);
        if (value !== null && !seen.has(String(value))) {
          seen.set(String(value), group.line);
        }
        return { ...group, item, known: row !== null, problems: [...reasons, ...problems] };
      });
      review(sheet, key, rows, result);
    }

    drawWay();
    steps.replaceChildren(
      panel("Ghép cột của file với trường", [
        sheets.length > 1
          ? h("div", { class: "sheet-choice" }, h("label", { for: "trang-tinh" }, "Trang tính"), selectInput("trang-tinh", String(index), sheets.map((item, at) => ({ value: String(at), title: item.name })), (value) => choose(sheets, Number(value))))
          : null,
        table([["Trường"], ["Cột trong file"], ["Giá trị đầu tiên"]], lines, ""),
        way,
      ], { flush: true }),
      result,
    );
    check().catch(fail);
  }

  function review(sheet, key, rows, place) {
    const good = rows.filter(({ problems }) => problems.length === 0);
    const bad = rows.filter(({ problems }) => problems.length > 0);
    const old = good.filter((row) => row.known).length;
    const progress = h("p", { class: "muted", role: "status", hidden: true });
    const start = button(`Nhập ${counted(good.length)}`, () => run().catch(fail), { disabled: good.length === 0 });
    const split = key === null || good.length === 0 ? "" : `, gồm ${counted(good.length - old)} mới và ${counted(old)} được cập nhật`;
    const skipped = bad.length > 0 ? ` ${counted(bad.length)} còn lỗi sẽ được bỏ qua.` : "";

    async function run() {
      problem.replaceChildren();
      start.disabled = true;
      progress.hidden = false;
      progress.textContent = "Đang nhập…";
      const results = await importRows(entity, key, good.map(({ item }) => item), (count) => (progress.textContent = `Đang nhập ${numberText(count)} trong ${counted(good.length)}…`));
      const refused = good.flatMap((row, index) => (results[index].done ? [] : [{ ...row, problems: [explained(new ApiError(0, results[index].message, results[index]), model, entity).text] }]));
      finish(sheet, results, [...bad, ...refused].toSorted((first, second) => first.line - second.line));
    }

    place.replaceChildren(
      panel("Kiểm tra trước khi nhập", [
        h("p", { class: "lead" }, `${bad.length === 0 ? `Cả ${counted(good.length)} đều` : counted(good.length)} nhập được${split}.${skipped}`),
        bad.length > 0 ? problemList(bad) : null,
        h("div", { class: "actions import-actions" }, start, progress),
      ]),
    );
  }

  function problemList(rows) {
    return [
      h("ul", { class: "import-problems" }, rows.slice(0, SHOWN).map(({ line, problems }) => h("li", {}, h("strong", {}, `Dòng ${line}. `), `${problems.join(". ")}.`.replace(/\.\.$/, ".")))),
      rows.length > SHOWN ? h("p", { class: "muted" }, `Và ${counted(rows.length - SHOWN)} khác.`) : null,
    ];
  }

  function finish(sheet, results, left) {
    const count = (kind) => results.filter(({ done }) => done === kind).length;
    const [added, changed, same] = ["added", "changed", "same"].map(count);
    const done = [added > 0 || changed === 0 ? `thêm ${counted(added)}` : null, changed > 0 ? `cập nhật ${counted(changed)}` : null].filter(Boolean);
    const titles = [...sheet.titles.map((title, at) => title || `Cột ${at + 1}`), "Lý do chưa nhập"];
    const columns = titles.map((title) => ({ title, kind: "text", width: 24 }));
    const cellsOf = (cells) => sheet.titles.map((_, at) => cellShown(cells[at], true) || null);
    const rest = () => saveSheet(`${entity.title} chưa nhập`, columns, left.flatMap(({ rows, problems }) => rows.map(({ cells }, index) => [...cellsOf(cells), index === 0 ? problems.join(". ") : null]))).catch(fail);
    chosen.textContent = "";
    steps.replaceChildren(
      panel("Kết quả", [
        notice(added + changed + same > 0 ? "success" : "warning", `Đã ${listed(done)}.${same > 0 ? ` ${counted(same)} không có gì thay đổi.` : ""}`),
        left.length > 0 ? h("p", { class: "lead" }, `${counted(left.length)} chưa nhập được:`) : null,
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

  const inside = entity.parts.length > 0 ? ` Mỗi ${listed(entity.lines.map((part) => inner(part.title)))} nằm trên một dòng, các ô của ${name} chỉ cần điền ở dòng đầu.` : "";
  return {
    title: `Nhập ${name} từ Excel`,
    back: [entity.path(), entity.title],
    content: [
      problem,
      panel("Chọn file", [
        h("p", { class: "lead" }, `Chọn file .xlsx hoặc .csv có dòng đầu là tên cột. Mỗi lần nhập tối đa ${counted(MOST)}.${inside}`),
        h("div", { class: "actions" }, opener.node, button("Tải file mẫu", template, { kind: "secondary" }), keys.length > 0 && entity.can("read") ? button("Tải dữ liệu đang có", current, { kind: "secondary" }) : null),
        chosen,
      ]),
      steps,
    ],
  };
}
