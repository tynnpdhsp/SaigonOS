// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { live } from "../../../../shared/js/components/morph.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { addView, VIEW_KINDS, VIEW_LIMIT } from "../../model/screens.js";
import { focusOn } from "./focus.js";
import { homePanel } from "./home.js";
import { lookPanel, menuPanel } from "./look.js";
import { placeNav, typeChoices } from "./pieces.js";
import { publicFormPanel } from "./publicform.js";
import { tabsPanel } from "./tabs.js";
import { viewRow } from "./viewrow.js";

const ABOUT = "Mỗi màn hình là một cách xem dữ liệu của bảng. Các màn hình hiện thành thẻ ở đầu trang, theo thứ tự dưới đây.";
const NONE = "Bảng đang có một danh sách mọi dòng. Thêm màn hình để chọn cột, bộ lọc hoặc xem theo cách khác.";
const NO_TABLE = "Ứng dụng chưa có bảng nào. Hãy thêm bảng ở mục Dữ liệu trước.";

export function screensView({ editor, open }) {
  const refresh = () => view.refresh();
  if (editor.manifest.entities[editor.selected]?.part_of) {
    editor.selected = Math.max(0, editor.manifest.entities.findIndex((entity) => !entity.part_of));
  }
  const view = live(draw);

  function choose(key) {
    editor.area = key === "home" || key === "look" ? key : "table";
    if (editor.area === "table") {
      editor.selected = Number(key);
    }
    editor.openedStep = null;
    refresh();
  }

  function toggle(part, index) {
    const same = editor.openedStep?.part === part && editor.openedStep.index === index;
    editor.openedStep = same ? null : { part, index };
    refresh();
  }

  function visit(place) {
    editor.visit = place;
    open("xem-thu");
  }

  function add(at, kind) {
    editor.change((manifest) => addView(manifest.entities[at], editor.published.entity(manifest.entities[at].name), kind, editor.kinds));
    editor.openedStep = { part: "views", index: editor.manifest.entities[at].views.length - 1 };
    refresh();
    focusOn(`man-hinh-${editor.openedStep.index}-ten`);
  }

  function nav() {
    const { entities, home = [] } = editor.manifest;
    return placeNav({
      title: "Màn hình",
      label: "Trang chủ, menu và các bảng",
      chosen: editor.area === "table" ? String(editor.selected) : editor.area,
      choose,
      places: [
        { key: "home", name: "Trang chủ", note: home.length > 0 ? `${home.length} khối` : "Chưa có", wrong: editor.problemsUnder("home").length },
        { key: "look", name: "Menu, màu và logo", note: null, wrong: editor.problemsUnder("menu").length + editor.problemsUnder("logo").length },
        ...entities.flatMap((entity, index) => {
          if (entity.part_of) {
            return [];
          }
          const count = entity.views?.length ?? 0;
          const note = [count > 0 ? `${count} màn hình` : "Một danh sách", entity.public ? "có biểu mẫu công khai" : null].filter(Boolean).join(", ");
          const wrong = ["views", "tabs", "public"].reduce((sum, part) => sum + editor.problemsUnder("entities", index, part).length, 0);
          return [{ key: String(index), name: entity.title || "Bảng chưa đặt tên", note, wrong }];
        }),
      ],
    });
  }

  function table(at) {
    const entity = editor.manifest.entities[at];
    if (!entity || entity.part_of) {
      return panel("Màn hình", h("p", { class: "empty" }, NO_TABLE));
    }
    const views = entity.views ?? [];
    const step = editor.openedStep;
    const title = entity.title || "bảng chưa đặt tên";
    const offered = VIEW_KINDS.map((option) => (option.fits(entity) ? { ...option, lacks: null } : option));
    return [
      panel(`Màn hình của ${title}`, [
        h("p", { class: "lead" }, views.length > 0 ? ABOUT : NONE),
        views.length > 0 ? h("ol", { class: "field-list" }, views.map((_, index) => viewRow({ editor, at, index, opened: step?.part === "views" && step.index === index, toggle: () => toggle("views", index), refresh, visit }))) : null,
        views.length < VIEW_LIMIT ? typeChoices("Thêm màn hình:", offered, (kind) => add(at, kind)) : null,
      ]),
      panel(`Trang chi tiết của ${title}`, tabsPanel({ editor, at, toggle, refresh })),
      panel(`Biểu mẫu công khai của ${title}`, publicFormPanel({ editor, at, refresh, visit })),
    ];
  }

  function draw() {
    editor.area ??= "home";
    const kit = { editor, toggle, refresh, visit };
    const main = { home: () => homePanel(kit), look: () => [lookPanel(kit), menuPanel(kit)], table: () => table(editor.selected) }[editor.area]();
    return h("div", { class: "builder" }, nav(), h("div", { class: "builder-main", "data-key": `phan-${editor.area}` }, main));
  }

  return view;
}
