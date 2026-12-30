// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { drawAccount } from "../../../shared/js/layout/account.js";
import { call } from "../../../shared/js/services/api.js";
import { login, logout, signIn } from "../../../shared/js/services/auth.js";

const NONE = "Tài khoản này chưa được cấp quyền dùng ứng dụng nào. Hãy liên hệ quản trị viên.";
const main = document.getElementById("main");

function item(app) {
  const mark = app.logo ? h("img", { src: app.logo, alt: "" }) : h("span", { class: "app-mark", "data-color": app.color }, icon("apps"));
  return h("li", {}, h("a", { href: app.url }, mark, h("span", {}, app.title), icon("right")));
}

async function start() {
  try {
    const claims = await signIn();
    drawAccount(claims, claims.preferred_username ?? "", logout);
    const apps = await call("/core/me/apps");
    main.replaceChildren(h("h1", {}, "Ứng dụng của bạn"), apps.length > 0 ? h("ul", { class: "my-apps" }, apps.map(item)) : notice("info", NONE));
  } catch (error) {
    main.replaceChildren(notice("error", error.message), button("Đăng nhập lại", login));
  }
}

start();
