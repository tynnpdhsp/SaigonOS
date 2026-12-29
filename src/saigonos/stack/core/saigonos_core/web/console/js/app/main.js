// SPDX-License-Identifier: Apache-2.0
import { h } from "../components/dom.js";
import { button, link } from "../components/link.js";
import { notice } from "../components/notice.js";
import { drawAccount } from "../layout/account.js";
import { drawFrame, drawMenu } from "../layout/frame.js";
import { login, logout, signIn } from "../services/auth.js";
import { find, HOME, MENU } from "./routes.js";

const BASE = "/console/";
const NEW_OTP = "Mã OTP của tài khoản vừa được thiết lập. Hãy đăng nhập lại bằng mật khẩu và mã OTP để dùng console.";
const main = document.getElementById("main");
let leaving = new AbortController();

function head({ title, text, tools, back }) {
  return h(
    "div",
    { class: "page-head" },
    h(
      "div",
      { class: "titles" },
      back ? h("p", { class: "back" }, link(back[0], back[1])) : null,
      h("h1", {}, title),
      text ? h("p", {}, text) : null,
    ),
    tools ? h("div", { class: "page-tools" }, tools) : null,
  );
}

export function go(path) {
  history.pushState(null, "", `${BASE}${path}`);
  show();
}

async function show() {
  leaving.abort();
  leaving = new AbortController();
  const { signal } = leaving;
  const path = location.pathname.slice(BASE.length) || HOME;
  const route = find(path);
  drawMenu(MENU, route?.menu);
  main.replaceChildren(h("p", { class: "muted" }, "Đang tải…"));
  window.scrollTo(0, 0);
  try {
    if (!route) {
      throw new Error("Không tìm thấy trang này.");
    }
    const query = new URLSearchParams(location.search);
    const page = await route.page({ params: route.params, query, signal, go });
    if (!signal.aborted) {
      document.title = `${page.title} - SaigonOS`;
      main.replaceChildren(head(page), ...page.content.filter(Boolean));
    }
  } catch (error) {
    if (!signal.aborted) {
      main.replaceChildren(notice("error", error.message), button("Thử lại", show, { kind: "secondary" }));
    }
  }
}

function followLinks(event) {
  const target = event.target.closest?.("a[data-page]");
  if (target && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
    event.preventDefault();
    go(target.getAttribute("href").slice(BASE.length));
  }
}

async function start() {
  drawFrame();
  try {
    const claims = await signIn();
    drawAccount(claims, logout);
    if (!claims.amr?.includes("otp")) {
      main.replaceChildren(notice("info", NEW_OTP), button("Đăng nhập lại", login));
      return;
    }
  } catch (error) {
    main.replaceChildren(notice("error", error.message), button("Đăng nhập lại", login));
    return;
  }
  document.addEventListener("click", followLinks);
  window.addEventListener("popstate", show);
  await show();
}

start();
