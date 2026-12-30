// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button, link } from "../../../shared/js/components/link.js";
import { panel } from "../../../shared/js/components/panel.js";
import { inner, paired } from "../../../shared/js/utils/names.js";
import { isImage, preview } from "../components/files.js";
import { filterBar } from "../components/filterbar.js";
import { listRows, PAGE_SIZE } from "../services/rows.js";
import { titleOn } from "../utils/cells.js";
import { shown } from "../utils/values.js";
import { sortOf } from "./list.js";

const NO_IMAGE = "Chưa có ảnh";

export async function galleryScreen(context) {
  const { model, entity, screen, asked, words, filters, open, signal } = context;
  const sort = asked.sort.length > 0 ? asked.sort : sortOf(screen);
  const [bar, { rows, total }] = await Promise.all([filterBar(context), listRows(model, entity, { words, filters, sort, page: asked.page }, signal)]);
  const columns = screen.columns.map((name) => entity.shown(name));
  const last = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const name = inner(entity.title);

  function tile(row) {
    const image = (row[screen.image] ?? []).find(isImage);
    return h(
      "li",
      { class: "gallery-item" },
      link(entity.pathOf(row), [image ? preview(image, "gallery-image") : h("span", { class: "gallery-blank" }, NO_IMAGE), h("span", { class: "gallery-name" }, paired(titleOn(model, entity, screen, row)))], "gallery-link"),
      columns.map((field) => {
        const value = shown(model, field, row);
        return value === null ? null : h("div", { class: "gallery-line" }, value);
      }),
    );
  }

  const pager =
    last > 1
      ? h(
          "div",
          { class: "pager" },
          h("span", { class: "muted" }, `Trang ${asked.page} trong ${last}`),
          button("Trang trước", () => open({ page: asked.page - 1 }), { kind: "secondary", disabled: asked.page <= 1 }),
          button("Trang sau", () => open({ page: asked.page + 1 }), { kind: "secondary", disabled: asked.page >= last }),
        )
      : null;
  const body = rows.length > 0 ? h("ol", { class: "gallery" }, rows.map(tile)) : h("p", { class: "empty" }, bar.narrowed ? `Không có ${name} nào ở đây.` : `Chưa có ${name} nào.`);
  return { tools: [], content: [panel(`${total} ${name}`, [bar.chips, body, pager], { tools: bar.tools, flush: true })] };
}
