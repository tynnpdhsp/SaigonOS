// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { selectInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { panel } from "../../../../shared/js/components/panel.js";
import { moved } from "../../model/manifest.js";
import { APP_COLORS, defaultMenu, MENU_ICONS, MENU_LIMIT, menuChoices, placeFrom, shownItem, tidyItem } from "../../model/pages.js";
import { said } from "../../model/problems.js";
import { keepLogo, logoOf } from "../../services/drafts.js";
import { small } from "./pieces.js";

const TYPES = ".png,.jpg,.jpeg,.webp,.svg";
const LARGEST = 200 * 1024;
const TOO_LARGE = "Logo có tối đa 200 KB.";
const images = new Map();
let refused = null;

function logoImage(editor, name, refresh) {
  if (!images.has(name)) {
    images.set(name, null);
    logoOf(editor.id, name)
      .then((blob) => images.set(name, URL.createObjectURL(blob)))
      .catch(() => images.delete(name))
      .then(refresh);
  }
  const url = images.get(name);
  return url ? h("img", { class: "logo-shown", src: url, alt: "Logo của ứng dụng" }) : h("span", { class: "logo-shown" });
}

export function lookPanel({ editor, refresh }) {
  const { color = "green", logo } = editor.manifest;

  async function pick({ target }) {
    const [file] = target.files;
    target.value = "";
    if (!file) {
      return;
    }
    refused = null;
    try {
      if (file.size > LARGEST) {
        throw new Error(TOO_LARGE);
      }
      const name = await keepLogo(editor.id, file);
      editor.change((manifest) => (manifest.logo = name));
    } catch (error) {
      refused = error.message;
      refresh();
    }
  }

  const wrong = editor.problemAt("logo");
  return panel(
    "Màu và logo",
    h(
      "div",
      { class: "fields" },
      h(
        "div",
        { class: "field field-wide", role: "radiogroup", "aria-label": "Màu chính", "data-key": "mau-chinh" },
        h("span", { class: "field-label" }, "Màu chính"),
        h(
          "div",
          { class: "swatches" },
          APP_COLORS.map(({ value, title }) =>
            h(
              "label",
              { class: "swatch-choice", "data-key": `mau-${value}` },
              h("input", { type: "radio", name: "mau-chinh", id: `mau-${value}`, checked: color === value, onchange: () => editor.change((manifest) => (value === "green" ? delete manifest.color : (manifest.color = value))) }),
              h("span", { class: "app-swatch", "data-color": value }),
              title,
            ),
          ),
        ),
        h("p", { class: "field-hint" }, "Dùng cho nút, liên kết và mục đang mở trên menu."),
      ),
      h(
        "div",
        { class: "field field-wide", "data-key": "logo" },
        h("span", { class: "field-label" }, "Logo"),
        h(
          "div",
          { class: "logo-row" },
          logo ? logoImage(editor, logo, refresh) : null,
          h("label", { class: "button button-secondary logo-pick" }, h("input", { type: "file", id: "chon-logo", class: "file-input", accept: TYPES, onchange: pick }), logo ? "Đổi logo" : "Chọn file"),
          logo ? button("Bỏ logo", () => editor.change((manifest) => delete manifest.logo), { kind: "secondary" }) : null,
        ),
        h("p", { class: "field-hint" }, "Ảnh PNG, JPG, WebP hoặc SVG, tối đa 200 KB. Chưa chọn thì dùng logo của SaigonOS."),
        refused || wrong ? h("p", { class: "field-problem", role: "alert" }, refused ?? said(wrong)) : null,
      ),
    ),
  );
}

const typing = { id: null };

export function menuPanel({ editor, refresh }) {
  const { menu } = editor.manifest;
  const change = (edit, key = null) =>
    editor.change((manifest) => {
      edit(manifest.menu, manifest);
      manifest.menu.forEach(tidyItem);
      if (manifest.menu.length === 0) {
        delete manifest.menu;
      }
    }, key);

  if (!menu) {
    const items = defaultMenu(editor.manifest).map((item) => shownItem(editor.manifest, item).title);
    return panel("Menu", [
      h("p", { class: "lead" }, items.length > 0 ? `Menu đang tự xếp theo thứ tự: ${items.join(", ")}.` : "Menu tự có một mục cho mỗi bảng."),
      button("Tự sắp xếp menu", () => editor.change((manifest) => (manifest.menu = defaultMenu(manifest))), { kind: "secondary", disabled: items.length === 0 }),
    ]);
  }

  function itemRow(item, index) {
    const known = shownItem(editor.manifest, item);
    const id = (part) => `menu-${index}-${part}`;
    const [found] = editor.problemsUnder("menu", index);
    const text = (part, placeholder, label) =>
      h("input", {
        id: id(part),
        type: "text",
        class: "input",
        autocomplete: "off",
        maxlength: "100",
        placeholder,
        "aria-label": label,
        value: item[part] ?? "",
        oninput: ({ target }) => change((list) => (list[index][part] = target.value), id(part)),
        onfocus: () => (typing.id = id(part)),
        onblur: () => {
          typing.id = null;
          refresh();
        },
      });
    const symbol = item.icon ?? known.icon;
    return h(
      "li",
      { class: item.group || typing.id === id("group") ? "menu-row grouped" : "menu-row", "data-key": `menu-${index}` },
      h("div", { class: "menu-icon" }, icon(symbol), selectInput(id("icon"), symbol, MENU_ICONS, (value) => change((list) => (list[index].icon = value === known.icon ? "" : value)), { "aria-label": "Biểu tượng" })),
      h("div", { class: "menu-text" }, text("title", known.title, "Chữ trên menu"), known.from ? h("span", { class: "muted" }, `${known.from}, màn hình ${known.title}`) : null),
      text("group", "Bắt đầu nhóm mới", "Tên nhóm bắt đầu từ mục này"),
      h(
        "div",
        { class: "menu-moves" },
        small("up", "Lên trên", () => change((list) => moved(list, index, index - 1)), index === 0),
        small("down", "Xuống dưới", () => change((list) => moved(list, index, index + 1)), index === menu.length - 1),
        small("close", "Bỏ khỏi menu", () => change((list) => list.splice(index, 1))),
      ),
      found ? h("p", { class: "field-problem" }, said(found)) : null,
    );
  }

  const left = menuChoices(editor.manifest);
  return panel(
    "Menu",
    [
      h("p", { class: "lead" }, "Để trống chữ trên menu thì dùng tên của trang, của màn hình hoặc của bảng. Bảng không có trên menu vẫn mở được từ các liên kết."),
      h("ol", { class: "menu-rows" }, menu.map(itemRow)),
      left.length > 0 && menu.length < MENU_LIMIT ? selectInput("menu-them", "", [{ value: "", title: "Thêm mục vào menu" }, ...left], (key) => key && change((list) => list.push(placeFrom(key))), { "aria-label": "Thêm mục vào menu", class: "input menu-add" }) : null,
    ],
    { tools: button("Để menu tự xếp", () => editor.change((manifest) => delete manifest.menu), { kind: "secondary" }) },
  );
}
