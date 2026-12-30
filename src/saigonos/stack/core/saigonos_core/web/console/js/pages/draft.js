// SPDX-License-Identifier: Apache-2.0
import { accessView } from "../components/draft/access.js";
import { automationsView } from "../components/draft/automations.js";
import { dataView } from "../components/draft/data.js";
import { flowView } from "../components/draft/flow.js";
import { infoView } from "../components/draft/info.js";
import { previewView } from "../components/draft/preview.js";
import { printsView } from "../components/draft/prints.js";
import { publishView } from "../components/draft/publish.js";
import { screensView } from "../components/draft/screens.js";
import { h, icon } from "../../../shared/js/components/dom.js";
import { link } from "../../../shared/js/components/link.js";
import { live } from "../../../shared/js/components/morph.js";
import { notice } from "../../../shared/js/components/notice.js";
import { moment } from "../../../shared/js/utils/format.js";
import { placeOf } from "../model/problems.js";
import { editorOf, forget } from "../services/drafts.js";

const TABS = [
  { path: "thong-tin", title: "Thông tin", view: infoView },
  { path: "du-lieu", title: "Dữ liệu", view: dataView },
  { path: "vai-tro", title: "Vai trò và quyền", view: accessView },
  { path: "quy-trinh", title: "Quy trình", view: flowView },
  { path: "tu-dong", title: "Tự động hóa", view: automationsView },
  { path: "man-hinh", title: "Màn hình", view: screensView },
  { path: "mau-in", title: "Mẫu in", view: printsView },
  { path: "xem-thu", title: "Xem thử", view: previewView },
  { path: "phat-hanh", title: "Phát hành", view: publishView },
];
const NAMELESS = "Ứng dụng chưa đặt tên";

function stateText(editor) {
  if (editor.state === "saved") {
    return `Đã lưu lúc ${moment(editor.savedAt)}`;
  }
  return editor.state === "failed" || editor.state === "conflict" ? "Chưa lưu được" : "Đang lưu…";
}

export async function draftPage({ params: [id, path = "du-lieu"], signal, go }) {
  const editor = await editorOf(id, signal);
  const base = `ban-nhap/${id}`;
  const open = (tab = path) => go(`${base}/${tab}`);
  const reload = () => {
    forget();
    open();
  };

  const tabs = live(() => {
    const wrong = editor.problems.map((problem) => placeOf(problem, editor.manifest).tab);
    return h(
      "nav",
      { class: "tabs", "aria-label": "Các bước tạo ứng dụng" },
      TABS.map((tab) => {
        const count = wrong.filter((name) => name === tab.path).length;
        const node = link(`${base}/${tab.path}`, [tab.title, count > 0 ? h("span", { class: "tag tag-red" }, String(count)) : null], "tab");
        if (tab.path === path) {
          node.setAttribute("aria-current", "page");
        }
        return node;
      }),
    );
  });
  const step = (symbol, title, list, act) =>
    h("button", { type: "button", class: "icon-button", title, "aria-label": title, disabled: list.length === 0, onclick: act }, icon(symbol));
  const tools = live(() =>
    h(
      "div",
      { class: "draft-tools" },
      h("span", { class: "muted", role: "status" }, stateText(editor)),
      step("undo", "Hoàn tác", editor.past, () => editor.undo()),
      step("redo", "Làm lại", editor.future, () => editor.redo()),
    ),
  );
  const trouble = live(() => {
    if (editor.state === "conflict") {
      return h("div", {}, notice("error", `${editor.failure} Những gì bạn vừa sửa chưa được lưu.`), h("button", { type: "button", class: "button button-secondary draft-reload", onclick: reload }, "Tải bản mới nhất"));
    }
    return h("div", {}, editor.state === "failed" ? notice("error", `${editor.failure} Hệ thống sẽ lưu lại ở lần sửa tiếp theo.`) : null);
  });
  const body = TABS.find((tab) => tab.path === path).view({ editor, signal, open, go });

  editor.listen(() => {
    [tabs, tools, trouble, body].forEach((part) => part.refresh());
    const title = document.querySelector(".page-head h1");
    if (title) {
      title.textContent = editor.manifest.title || NAMELESS;
    }
  }, signal);
  requestAnimationFrame(() => tabs.node.querySelector("[aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" }));
  return {
    title: editor.manifest.title || NAMELESS,
    back: ["ung-dung", "Ứng dụng"],
    tools: tools.node,
    content: [trouble.node, tabs.node, body.node],
  };
}
