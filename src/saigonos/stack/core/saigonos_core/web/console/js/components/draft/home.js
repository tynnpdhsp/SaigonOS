// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { moved } from "../../model/manifest.js";
import { addBlock, BLOCK_KINDS, BLOCK_LIMIT, blockSentence, CHARTS, dropBlock, FIRST_ROWS, openTables, PERIODS, tidyBlock, turnBlock } from "../../model/pages.js";
import { said } from "../../model/problems.js";
import { dated, groupable, setSide } from "../../model/screens.js";
import { focusOn } from "./focus.js";
import { named, openedRow, rolesInput, sideInput, typeChoices } from "./pieces.js";
import { measureInputs, whereInput } from "./viewrow.js";

const ABOUT = "Trang đầu tiên khi mở ứng dụng. Số liệu tính theo quyền của người xem, nên mỗi người thấy số của mình.";
const ALL_TIME = { value: "", title: "Mọi thời gian" };
const MADE_AT = { value: "", title: "Lúc tạo" };
const NO_VIEW = { value: "", title: "Danh sách của bảng" };
const ROWS = [3, 5, 8, 10, 15, 20].map((count) => ({ value: String(count), title: `${count} dòng` }));

export function homePanel({ editor, toggle, refresh, visit }) {
  const blocks = editor.manifest.home ?? [];
  const { kinds } = editor;
  const step = editor.openedStep;
  const tables = openTables(editor.manifest);

  function blockRow(block, index) {
    const entity = editor.manifest.entities.find((item) => item.name === block.table);
    const id = (...parts) => ["khoi", index, ...parts].join("-");
    const problem = (...path) => {
      const found = editor.problemAt("home", index, ...path);
      return found && said(found);
    };
    const under = (...path) => {
      const [found] = editor.problemsUnder("home", index, ...path);
      return found && said(found);
    };
    const change = (edit, key = null) =>
      editor.change((manifest) => {
        const target = manifest.home[index];
        edit(target, manifest.entities.find((item) => item.name === target.table), manifest);
        tidyBlock(target);
      }, key && id(key));
    const side = (key) => ({ field, each }) =>
      change((target, owner) => {
        setSide(target, key, field, owner, kinds);
        if (each) {
          target[key].each = each;
        }
      });
    const title = (name, more) => labeled(id("ten"), name, textInput(id("ten"), block.title, (typed) => change((target) => (target.title = typed), "ten"), { maxlength: "100", onblur: refresh }), { problem: problem("title") ?? (block.title ? null : problem()), ...more });

    function dataInputs() {
      const views = (entity?.views ?? []).filter((view) => block.kind !== "list" || !view.kind).map((view) => ({ value: view.name, title: view.title }));
      const groups = entity ? groupable(entity, kinds) : [];
      return [
        labeled(id("bang"), "Lấy từ bảng", selectInput(id("bang"), block.table, [...(entity ? [] : [{ value: block.table, title: "Chọn bảng" }]), ...tables.map((table) => ({ value: table.name, title: table.title }))], (table) => change((target, _, manifest) => turnBlock(manifest, target, table, kinds))), { problem: under("table") }),
        block.kind === "chart" ? labeled(id("kieu"), "Kiểu biểu đồ", selectInput(id("kieu"), block.chart ?? "bar", CHARTS, (chart) => change((target) => (target.chart = chart)))) : null,
        entity && block.kind !== "list" ? measureInputs({ id, item: block, entity, kinds, change, problem, under }) : null,
        entity && block.kind === "chart"
          ? [
              sideInput({ id: id("by"), title: block.chart === "pie" ? "Mỗi phần là một" : "Trục ngang là", side: block.by, fields: groups, entity, kinds, put: side("by"), problem: under("by") }),
              sideInput({ id: id("split"), title: "Chia màu theo", side: block.split, fields: groups, entity, kinds, none: "Một màu", put: side("split"), problem: under("split") }),
            ]
          : null,
        entity && block.kind === "number"
          ? [
              labeled(id("ky"), "Trong khoảng", selectInput(id("ky"), block.period ?? "", [ALL_TIME, ...PERIODS], (period) => change((target) => (target.period = period))), { hint: block.period ? "Có thêm dòng so với kỳ trước." : null }),
              block.period ? labeled(id("ngay"), "Tính theo ngày ở", selectInput(id("ngay"), block.date ?? "", [MADE_AT, ...named(dated(entity, kinds).filter((field) => field.name !== "created_at"))], (date) => change((target) => (target.date = date))), { problem: under("date") }) : null,
            ]
          : null,
        block.kind === "list" ? labeled(id("dong"), "Số dòng", selectInput(id("dong"), String(block.rows ?? FIRST_ROWS), ROWS, (rows) => change((target) => (target.rows = Number(rows))))) : null,
        labeled(id("mo"), block.kind === "list" ? "Cột và bộ lọc lấy từ" : "Bấm vào thì mở", selectInput(id("mo"), block.view ?? "", [NO_VIEW, ...views], (view) => change((target) => (target.view = view))), { problem: under("view") }),
        entity ? whereInput({ id: id("loc"), title: block.kind === "list" ? "Chỉ hiện các dòng" : "Chỉ tính các dòng", none: block.view && block.kind === "list" ? "Theo bộ lọc của màn hình đã chọn." : "Mọi dòng mà người xem có quyền.", where: block.where, entity, kinds, change: (edit, key) => change((target) => edit((target.where ??= [])), key), under, refresh }) : null,
      ];
    }

    const details = () =>
      h(
        "div",
        { class: "field-editor" },
        h(
          "div",
          { class: "fields" },
          block.kind === "text"
            ? [title("Tiêu đề", { hint: "Để trống thì khối chỉ có đoạn chữ." }), labeled(id("chu"), "Nội dung", h("textarea", { id: id("chu"), class: "input", rows: "3", maxlength: "2000", oninput: ({ target: { value } }) => change((target) => (target.text = value), "chu"), onblur: refresh }, block.text), { wide: true, needed: true, problem: problem("text") ?? problem() })]
            : [title("Tên khối", { needed: true }), dataInputs()],
          rolesInput({ id: id("vai-tro"), title: "Vai trò thấy khối này", hint: "Không chọn vai trò nào thì ai xem được dữ liệu đều thấy.", manifest: editor.manifest, roles: block.roles, change: (roles) => change((target) => (target.roles = roles)) }),
        ),
        h(
          "div",
          { class: "actions" },
          button("Lên trên", () => {
            editor.openedStep = { part: "home", index: index - 1 };
            editor.change((manifest) => moved(manifest.home, index, index - 1));
          }, { kind: "secondary", symbol: "up", disabled: index === 0 }),
          button("Xóa khối", () => {
            editor.openedStep = null;
            editor.change((manifest) => dropBlock(manifest, manifest.home[index]));
          }, { kind: "danger-line", symbol: "trash" }),
        ),
      );
    return openedRow({ key: `home-${index}`, opened: step?.part === "home" && step.index === index, title: block.title || (block.kind === "text" ? block.text.slice(0, 80) || "Đoạn chữ còn trống" : "Khối chưa có tên"), sentence: blockSentence(editor.manifest, block), tags: block.roles?.length ? [`${block.roles.length} vai trò`] : [], wrong: Boolean(under()), toggle: () => toggle("home", index), details });
  }

  const add = (kind) => {
    editor.change((manifest) => addBlock(manifest, kind, kinds));
    editor.openedStep = { part: "home", index: editor.manifest.home.length - 1 };
    refresh();
    focusOn(`khoi-${editor.openedStep.index}-${kind === "text" ? "chu" : "ten"}`);
  };
  const offered = BLOCK_KINDS.filter(({ kind }) => kind === "text" || tables.length > 0);
  return panel(
    "Trang chủ",
    [
      h("p", { class: "lead" }, ABOUT),
      blocks.length > 0 ? h("ol", { class: "field-list" }, blocks.map(blockRow)) : null,
      blocks.length < BLOCK_LIMIT ? typeChoices(blocks.length > 0 ? "Thêm khối:" : "Ứng dụng chưa có trang chủ. Hãy chọn khối đầu tiên:", offered, add) : null,
    ],
    { tools: blocks.length > 0 ? button("Xem thử trang chủ", () => visit({ path: "trang-chu" }), { kind: "secondary" }) : null },
  );
}
