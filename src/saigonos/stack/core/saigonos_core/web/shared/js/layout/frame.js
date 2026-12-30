// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../components/dom.js";
import { today } from "../utils/format.js";
import { BASE } from "../utils/site.js";

const node = (id) => document.getElementById(id);

function toggleMenu(opened) {
  node("sidebar").classList.toggle("open", opened);
  node("backdrop").hidden = !opened;
  node("menu-toggle").setAttribute("aria-expanded", String(opened));
}

function collapse() {
  const collapsed = node("layout").classList.toggle("collapsed");
  node("collapse").setAttribute("aria-expanded", String(!collapsed));
  node("collapse").setAttribute("aria-label", collapsed ? "Mở rộng menu" : "Thu gọn menu");
}

export function drawFrame() {
  node("today").textContent = today();
  node("menu-close").append(icon("close"));
  node("menu-toggle").append(icon("menu"));
  node("collapse").append(icon("back"));
  node("menu-toggle").addEventListener("click", () => toggleMenu(true));
  node("menu-close").addEventListener("click", () => toggleMenu(false));
  node("backdrop").addEventListener("click", () => toggleMenu(false));
  node("collapse").addEventListener("click", collapse);
}

export function drawMenu(group, items, current) {
  toggleMenu(false);
  node("menu").replaceChildren(
    ...(group ? [h("p", { class: "menu-group" }, group)] : []),
    ...items.flatMap((item) => [
      ...(item.group ? [h("p", { class: "menu-group" }, item.group)] : []),
      h(
        "a",
        {
          href: `${BASE}${item.path}`,
          class: "menu-item",
          title: item.label,
          "aria-current": item.path === current ? "page" : null,
          "data-page": true,
        },
        icon(item.icon),
        h("span", {}, item.label),
        h("em", { class: "menu-count", hidden: true }),
      ),
    ]),
  );
}

export function countInMenu(path, count) {
  const found = [...node("menu").querySelectorAll("a")].find((item) => item.getAttribute("href") === `${BASE}${path}`);
  const badge = found?.querySelector(".menu-count");
  if (badge) {
    badge.textContent = String(count);
    badge.hidden = count === 0;
  }
}
