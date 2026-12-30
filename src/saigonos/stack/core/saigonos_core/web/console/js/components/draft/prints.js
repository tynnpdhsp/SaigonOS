// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { live } from "../../../../shared/js/components/morph.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { addPrint, PRINT_LIMIT, PRINT_STARTS } from "../../model/prints.js";
import { focusOn } from "./focus.js";
import { placeNav, typeChoices } from "./pieces.js";
import { printRow } from "./printrow.js";

const ABOUT = "Trang chi tiết có nút In cho mỗi mẫu. In ra giấy A4, lưu thành PDF hoặc tải về file Word. Phông chữ, cỡ chữ, lề và phần đầu theo Nghị định\u00a030/2020/NĐ\u2011CP.";
const NO_TABLE = "Ứng dụng chưa có bảng nào. Hãy thêm bảng ở mục Dữ liệu trước.";

export function printsView({ editor, open }) {
  const refresh = () => view.refresh();
  if (editor.manifest.entities[editor.selected]?.part_of) {
    editor.selected = Math.max(0, editor.manifest.entities.findIndex((entity) => !entity.part_of));
  }
  const view = live(draw);

  function toggle(index) {
    const same = editor.openedStep?.part === "prints" && editor.openedStep.index === index;
    editor.openedStep = same ? null : { part: "prints", index };
    refresh();
  }

  function visit(place) {
    editor.visit = place;
    open("xem-thu");
  }

  function add(at, start) {
    editor.change((manifest) => addPrint(manifest, manifest.entities[at], editor.published.entity(manifest.entities[at].name), start));
    editor.openedStep = { part: "prints", index: editor.manifest.entities[at].prints.length - 1 };
    refresh();
    focusOn(`mau-in-${editor.openedStep.index}-ten`);
  }

  function draw() {
    const at = editor.selected;
    const entity = editor.manifest.entities[at];
    if (!entity || entity.part_of) {
      return h("div", {}, panel("Mẫu in", h("p", { class: "empty" }, NO_TABLE)));
    }
    const prints = entity.prints ?? [];
    const step = editor.openedStep;
    const nav = placeNav({
      title: "Bảng",
      label: "Các bảng của ứng dụng",
      chosen: String(at),
      choose(key) {
        editor.selected = Number(key);
        editor.openedStep = null;
        refresh();
      },
      places: editor.manifest.entities.flatMap((item, index) => (item.part_of ? [] : [{ key: String(index), name: item.title || "Bảng chưa đặt tên", note: item.prints?.length ? `${item.prints.length} mẫu in` : "Chưa có mẫu in", wrong: editor.problemsUnder("entities", index, "prints").length }])),
    });
    return h(
      "div",
      { class: "builder" },
      nav,
      h(
        "div",
        { class: "builder-main", "data-key": `in-${at}` },
        panel(`Mẫu in của ${entity.title || "bảng chưa đặt tên"}`, [
          h("p", { class: "lead" }, ABOUT),
          prints.length > 0 ? h("ol", { class: "field-list" }, prints.map((_, index) => printRow({ editor, at, index, opened: step?.part === "prints" && step.index === index, toggle: () => toggle(index), refresh, visit }))) : null,
          prints.length < PRINT_LIMIT ? typeChoices(prints.length > 0 ? "Thêm mẫu in:" : "Hãy chọn cách bắt đầu:", PRINT_STARTS, (start) => add(at, start)) : null,
        ]),
      ),
    );
  }

  return view;
}
