// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { selectInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { notice } from "../../../../shared/js/components/notice.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { BASE } from "../../../../shared/js/utils/site.js";
import { listTemplates, logoOf, modelOf } from "../../services/drafts.js";
import { rowsFromSheets } from "../../services/sheets.js";
import { problemList } from "./problems.js";

const ROLE = "vai-tro-xem";
const PERSON = "nguoi-xem";
const SHOWN = 200;
const VISITOR = { value: "", title: "Người chưa đăng nhập" };
const SCREENS = [
  { value: "wide", title: "Máy tính" },
  { value: "narrow", title: "Điện thoại" },
];

// Trong các vai trò thấy màn hình cần mở, chọn vai trò xem được nhiều trường nhất rồi tới nhiều dòng nhất
function viewerOf(model, { table, roles = [] }) {
  const entity = model.entities.find((item) => item.name === table);
  const offered = model.roles.filter((role) => roles.length === 0 || roles.includes(role.name));
  const scope = (role) => Math.max(0, ...(entity?.access ?? []).filter((rule) => rule.roles.includes(role.name) && rule.allow.includes("read")).map((rule) => (rule.own || rule.unit || rule.person ? 1 : 2)));
  const blind = (role) => (entity?.fields ?? []).filter(({ viewers }) => viewers.length > 0 && !viewers.includes(role.name)).length;
  const reads = (role) => Number(scope(role) > 0);
  return offered.toSorted((one, two) => reads(two) - reads(one) || blind(one) - blind(two) || scope(two) - scope(one))[0];
}

export function previewView({ editor, signal, open }) {
  const node = h("div", {}, panel("Xem thử", h("p", { class: "muted" }, "Đang chuẩn bị màn hình…")));

  async function start() {
    await editor.flush();
    if (editor.problems.length > 0) {
      node.replaceChildren(panel("Chưa xem thử được", problemList(editor, open)));
      return;
    }
    const model = await modelOf(editor.id, signal);
    const template = editor.template && (await listTemplates(signal)).find((item) => item.name === editor.template);
    const sheets = await rowsFromSheets(editor, signal, SHOWN);
    const samples = { ...template?.samples, ...Object.fromEntries(sheets.map(({ name, rows }) => [name, rows])) };
    const logo = model.logo && (await logoOf(editor.id, model.logo, signal));
    // Biểu mẫu công khai được xem với tư cách người chưa đăng nhập, khi đó ô Người xem chọn biểu mẫu
    const { visit } = editor;
    const forms = model.entities.filter((entity) => entity.form);
    let role = visit?.form ? null : ((visit && viewerOf(model, visit)) ?? model.roles[0]);
    let person = visit?.form ?? null;
    editor.visit = null;
    const people = h("select", { id: PERSON, class: "input", "aria-label": "Người xem", onchange: ({ target }) => reload(target.value) });
    const frame = h("iframe", { class: "preview", src: `${BASE}xem-thu/`, title: "Màn hình của ứng dụng" });

    function listen({ origin, source, data }) {
      if (origin !== location.origin || source !== frame.contentWindow) {
        return;
      }
      if (data.ready) {
        frame.contentWindow.postMessage({ model, role, person, tables: editor.tables, samples, logo, visit: visit?.form ? null : visit }, location.origin);
      } else if (data.people) {
        people.replaceChildren(...data.people.map((item) => h("option", { value: item.id, selected: item.id === data.person }, [item.name, item.unit].filter(Boolean).join(", "))));
      } else if (data.tables) {
        editor.tables = data.tables;
      }
    }

    function reload(someone = person) {
      person = someone;
      frame.contentWindow.location.replace(`${BASE}xem-thu/`);
    }

    window.addEventListener("message", listen, { signal });
    node.replaceChildren(
      panel("Xem thử", h("div", { class: "preview-area" }, frame), {
        flush: true,
        tools: h(
          "div",
          { class: "toolbar preview-tools" },
          h("label", { for: ROLE }, "Xem với vai trò"),
          selectInput(ROLE, role?.name ?? "", [...model.roles.map((item) => ({ value: item.name, title: item.description })), ...(forms.length > 0 ? [VISITOR] : [])], (name) => {
            role = model.roles.find((item) => item.name === name) ?? null;
            reload(null);
          }),
          people,
          selectInput("man-hinh", "wide", SCREENS, (value) => frame.classList.toggle("narrow", value === "narrow"), { "aria-label": "Cỡ màn hình" }),
          button("Tạo lại dữ liệu mẫu", () => {
            editor.tables = null;
            reload();
          }, { kind: "secondary" }),
        ),
      }),
      h("p", { class: "muted preview-note" }, "Dữ liệu ở đây chỉ để thử và nằm trong trình duyệt. Thêm, sửa, xóa thoải mái, dữ liệu thật không bị ảnh hưởng."),
    );
  }

  start().catch((error) => {
    if (error.name !== "AbortError") {
      node.replaceChildren(panel("Xem thử", notice("error", error.message)));
    }
  });
  return { node, refresh() {} };
}
