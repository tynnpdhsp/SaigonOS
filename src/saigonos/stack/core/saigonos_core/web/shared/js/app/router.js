// SPDX-License-Identifier: Apache-2.0
import { h } from "../components/dom.js";
import { button, link } from "../components/link.js";
import { notice } from "../components/notice.js";
import { BASE } from "../utils/site.js";

const main = document.getElementById("main");
let leaving = new AbortController();
let site = null;
let said = null;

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

export function go(path, message = null, kind = "success") {
  history.pushState(null, "", `${BASE}${path}`);
  said = message && { message, kind };
  show();
}

async function show() {
  leaving.abort();
  leaving = new AbortController();
  const { signal } = leaving;
  const last = said;
  said = null;
  const route = site.find(location.pathname.slice(BASE.length) || site.home);
  site.menu(route?.menu);
  main.replaceChildren(h("p", { class: "muted" }, "Đang tải…"));
  window.scrollTo(0, 0);
  try {
    if (!route) {
      throw new Error("Không tìm thấy trang này.");
    }
    const query = new URLSearchParams(location.search);
    const page = await route.page({ params: route.params, query, signal, go });
    if (!signal.aborted) {
      document.title = `${page.title} - ${site.name}`;
      main.replaceChildren(head(page), ...[last && notice(last.kind, last.message), ...page.content].filter(Boolean));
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

export function open(options) {
  site = options;
  document.addEventListener("click", followLinks);
  window.addEventListener("popstate", show);
  return show();
}
