// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../components/dom.js";
import { fullName } from "../utils/format.js";
import { CLIENT } from "../utils/site.js";

const PORTAL = "portal";

export function drawAccount(claims, position, logout, more = []) {
  const name = fullName(claims);
  const button = h(
    "button",
    { type: "button", class: "account", "aria-haspopup": "true", "aria-expanded": "false", "aria-controls": "account-panel" },
    h("span", { class: "avatar" }, icon("account")),
    h("span", { class: "account-text" }, h("strong", {}, name), h("span", {}, position)),
    icon("down"),
  );
  const panel = h(
    "div",
    { class: "account-panel", id: "account-panel", hidden: true },
    h("div", { class: "account-head" }, h("strong", {}, name), h("span", {}, claims.preferred_username ?? "")),
    h(
      "a",
      { class: "account-item", href: "/auth/realms/saigonos/account/", target: "_blank", rel: "noopener" },
      icon("settings"),
      "Tài khoản và mật khẩu",
    ),
    CLIENT === PORTAL ? null : h("a", { class: "account-item", href: `/${PORTAL}/` }, icon("apps"), "Ứng dụng của bạn"),
    more.map((item) => h("button", { type: "button", class: "account-item", onclick: () => toggle(false) || item.open() }, icon(item.icon), item.label)),
    h("button", { type: "button", class: "account-item", onclick: logout }, icon("logout"), "Đăng xuất"),
  );
  const toggle = (opened) => {
    panel.hidden = !opened;
    button.setAttribute("aria-expanded", String(opened));
  };
  button.addEventListener("click", (event) => {
    event.stopPropagation();
    toggle(panel.hidden);
  });
  panel.addEventListener("click", (event) => event.stopPropagation());
  document.addEventListener("click", () => toggle(false));
  document.addEventListener("keydown", (event) => event.key === "Escape" && toggle(false));
  const area = document.getElementById("account-area");
  area.replaceChildren(button, panel);
  area.hidden = false;
}

export function drawPerson(name, position) {
  const area = document.getElementById("account-area");
  area.replaceChildren(
    h("div", { class: "account account-still" }, h("span", { class: "avatar" }, icon("account")), h("span", { class: "account-text" }, h("strong", {}, name), h("span", {}, position))),
  );
  area.hidden = false;
}
