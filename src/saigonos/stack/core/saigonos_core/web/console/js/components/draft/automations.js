// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { live } from "../../../../shared/js/components/morph.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { addAutomation, AUTOMATION_LIMIT, EVENTS, momentFields } from "../../model/automations.js";
import { automationRow } from "./automation.js";
import { focusOn } from "./focus.js";

const NO_TABLE = "Ứng dụng chưa có bảng nào. Hãy thêm bảng ở mục Dữ liệu trước.";
const ABOUT = "Hệ thống tự gửi thông báo, đổi giá trị hoặc thêm dòng khi dữ liệu thay đổi hoặc tới giờ đã hẹn. Mỗi lần chạy được ghi vào nhật ký ở trang của ứng dụng.";
const EXAMPLES = {
  create: "Báo cho bộ phận tiếp nhận khi có yêu cầu mới",
  change: "Báo quản lý khi thiết bị chuyển sang Hỏng",
  state: "Đổi tình trạng thiết bị khi phiếu mượn được trả",
  late: "Báo giám đốc khi đơn chờ duyệt quá lâu",
  day: "Nhắc trước hạn trả một ngày",
  schedule: "Mỗi thứ Hai nhắc các việc chưa xong",
};

export function automationsView({ editor }) {
  const refresh = () => view.refresh();
  if (editor.manifest.entities[editor.selected]?.part_of) {
    editor.selected = Math.max(0, editor.manifest.entities.findIndex((entity) => !entity.part_of));
  }
  const view = live(draw);

  function select(index) {
    editor.selected = index;
    editor.openedStep = null;
    refresh();
  }

  function toggle(index) {
    const same = editor.openedStep?.part === "automations" && editor.openedStep.index === index;
    editor.openedStep = same ? null : { part: "automations", index };
    refresh();
  }

  function add(at, event) {
    const published = editor.published.entity(editor.manifest.entities[at].name);
    editor.change((manifest) => addAutomation(manifest, manifest.entities[at], published, event));
    editor.openedStep = { part: "automations", index: editor.manifest.entities[at].automations.length - 1 };
    refresh();
    focusOn(`viec-${editor.openedStep.index}-ten`);
  }

  function tables() {
    return h(
      "nav",
      { class: "panel tables", "aria-label": "Các bảng của ứng dụng" },
      h("div", { class: "panel-head" }, h("h2", {}, "Bảng")),
      h(
        "ul",
        { class: "table-list" },
        editor.manifest.entities.map((entity, index) => {
          if (entity.part_of) {
            return null;
          }
          const wrong = editor.problemsUnder("entities", index, "automations").length;
          const count = entity.automations?.length ?? 0;
          return h(
            "li",
            { "data-key": `bang-${index}` },
            h(
              "button",
              { type: "button", class: "table-item", "aria-current": index === editor.selected ? "true" : null, onclick: () => select(index) },
              h("span", { class: "table-name" }, entity.title || "Bảng chưa đặt tên", h("span", { class: "table-part" }, count > 0 ? `${count} việc tự động` : "Chưa có việc tự động")),
              wrong > 0 ? h("span", { class: "tag tag-red" }, String(wrong)) : null,
            ),
          );
        }),
      ),
    );
  }

  function draw() {
    const at = editor.selected;
    const entity = editor.manifest.entities[at];
    if (!entity || entity.part_of) {
      return h("div", {}, panel("Tự động hóa", h("p", { class: "empty" }, NO_TABLE)));
    }
    const items = entity.automations ?? [];
    const offered = EVENTS.filter((option) => (!option.flow || entity.workflow) && (option.event !== "day" || momentFields(entity).length > 0) && (option.event !== "late" || entity.workflow.states.some((state) => state.deadline)));
    const step = editor.openedStep;
    return h(
      "div",
      { class: "builder" },
      tables(),
      h(
        "div",
        { class: "builder-main" },
        panel(`Tự động hóa của ${entity.title || "bảng chưa đặt tên"}`, [
          h("p", { class: "lead" }, ABOUT),
          items.length > 0 ? h("ol", { class: "field-list" }, items.map((_, index) => automationRow({ editor, at, index, opened: step?.part === "automations" && step.index === index, toggle: () => toggle(index), refresh }))) : null,
          items.length < AUTOMATION_LIMIT
            ? h("div", { class: "type-choices" }, h("p", { class: "muted" }, items.length > 0 ? "Thêm việc tự động:" : "Hãy chọn lúc chạy cho việc đầu tiên:"), h("ul", {}, offered.map(({ event, title }) => h("li", {}, h("button", { type: "button", class: "type-choice", onclick: () => add(at, event) }, h("strong", {}, title), h("span", {}, EXAMPLES[event]))))))
            : null,
        ]),
      ),
    );
  }

  return view;
}
