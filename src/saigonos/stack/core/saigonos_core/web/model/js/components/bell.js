// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { moment } from "../../../shared/js/utils/format.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { noticesOf, readAll, readNotice } from "../services/rows.js";

const NONE = "Chưa có thông báo nào.";
const FULL = 50;

export function drawBell(go) {
  const area = document.getElementById("bell-area");
  const count = h("span", { class: "bell-count", hidden: true });
  const opener = h("button", { type: "button", class: "icon-button", "aria-haspopup": "true", "aria-expanded": "false", "aria-controls": "bell-panel", "aria-label": "Thông báo" }, icon("bell"), count);
  const list = h("ol", { class: "notices" });
  const clear = h("button", { type: "button", class: "text-button", onclick: () => readAll().then(refresh) }, "Đánh dấu đã đọc hết");
  const box = h("div", { class: "bell-panel", id: "bell-panel", hidden: true }, h("div", { class: "bell-head" }, h("strong", {}, "Thông báo"), clear), list);

  function toggle(opened) {
    box.hidden = !opened;
    opener.setAttribute("aria-expanded", String(opened));
  }

  async function visit(notice) {
    toggle(false);
    if (!notice.read_at) {
      await readNotice(notice).catch(() => {});
    }
    if (notice.link && !notice.link.startsWith("/")) {
      go(notice.link);
    } else if (notice.link?.startsWith(BASE)) {
      go(notice.link.slice(BASE.length));
    } else if (notice.link) {
      location.assign(notice.link);
    }
    refresh();
  }

  function draw(notices) {
    const unread = notices.filter((notice) => !notice.read_at).length;
    count.textContent = unread >= FULL ? `${FULL}+` : String(unread);
    count.hidden = unread === 0;
    clear.hidden = unread === 0;
    opener.setAttribute("aria-label", unread > 0 ? `Thông báo, ${unread} chưa đọc` : "Thông báo");
    list.replaceChildren(
      ...(notices.length > 0
        ? notices.map((notice) =>
            h(
              "li",
              { class: notice.read_at ? null : "unread" },
              h("button", { type: "button", onclick: () => visit(notice) }, h("strong", {}, notice.title), notice.body ? h("span", {}, notice.body) : null, h("time", {}, moment(notice.created_at))),
            ),
          )
        : [h("li", { class: "empty" }, NONE)]),
    );
  }

  async function refresh() {
    draw(await noticesOf(FULL).catch(() => []));
  }

  opener.addEventListener("click", (event) => {
    event.stopPropagation();
    toggle(box.hidden);
    if (!box.hidden) {
      refresh();
    }
  });
  box.addEventListener("click", (event) => event.stopPropagation());
  document.addEventListener("click", () => toggle(false));
  document.addEventListener("keydown", (event) => event.key === "Escape" && toggle(false));
  area.replaceChildren(opener, box);
  area.hidden = false;
  refresh();
  return refresh;
}
