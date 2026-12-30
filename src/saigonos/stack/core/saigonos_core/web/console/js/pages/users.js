// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button, link, outside } from "../../../shared/js/components/link.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { lines, row, table } from "../../../shared/js/components/table.js";
import { api } from "../../../shared/js/services/api.js";
import { countUsers, rolesOf, users } from "../services/keycloak.js";
import { fullName } from "../../../shared/js/utils/format.js";

const PAGE_SIZE = 20;
const KEYCLOAK = "/auth/admin/saigonos/console/#/saigonos/users";
const HEADERS = [["Người dùng"], ["Email"], ["Vai trò"], ["Tài khoản"], [""]];

function userRow(person, roles, known) {
  const mine = roles.map((role) => role.name).filter((name) => name === "admin" || known.has(name));
  return row(
    lines(link(`nguoi-dung/${person.id}`, fullName(person)), person.username),
    h("td", { class: "wrap" }, person.email ?? ""),
    h("div", { class: "tags" }, mine.length > 0 ? mine.map((name) => tag(name, name === "admin" ? "gold" : "blue")) : "Chưa có"),
    person.enabled ? tag("Đang bật", "green") : tag("Đã tắt", "gray"),
    h("td", { class: "end" }, link(`nguoi-dung/${person.id}`, "Chọn vai trò")),
  );
}

export async function usersPage({ query, signal, go }) {
  const search = query.get("tim") ?? "";
  const page = Math.max(1, Number.parseInt(query.get("trang") ?? "1", 10) || 1);
  const [apps, people, total] = await Promise.all([
    api("apps", { signal }),
    users(search, (page - 1) * PAGE_SIZE, PAGE_SIZE, signal),
    countUsers(search, signal),
  ]);
  const known = new Set(apps.flatMap((app) => app.roles.map((role) => role.name)));
  const roles = await Promise.all(people.map((person) => rolesOf(person.id, signal)));
  const last = Math.max(1, Math.ceil(total / PAGE_SIZE));

  function open(text, number) {
    const next = new URLSearchParams();
    if (text) {
      next.set("tim", text);
    }
    if (number > 1) {
      next.set("trang", String(number));
    }
    go(`nguoi-dung${next.size > 0 ? `?${next}` : ""}`);
  }

  const input = h("input", { type: "search", name: "tim", value: search, placeholder: "Tên, email hoặc tên đăng nhập", "aria-label": "Tìm người dùng" });
  const form = h("form", { class: "toolbar", role: "search" }, input, button("Tìm", () => form.requestSubmit(), { kind: "secondary" }));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    open(input.value.trim(), 1);
  });
  const rows = people.map((person, index) => userRow(person, roles[index], known));
  const pager =
    last > 1
      ? h(
          "div",
          { class: "pager" },
          h("span", { class: "muted" }, `Trang ${page} trong ${last}, ${total} người dùng`),
          button("Trang trước", () => open(search, page - 1), { kind: "secondary", disabled: page <= 1 }),
          button("Trang sau", () => open(search, page + 1), { kind: "secondary", disabled: page >= last }),
        )
      : null;
  return {
    title: "Người dùng",
    text: "Chọn vai trò của từng người ở từng ứng dụng.",
    tools: [outside(KEYCLOAK, "Tạo tài khoản ở Keycloak", "button button-secondary")],
    content: [
      panel("Danh sách người dùng", [table(HEADERS, rows, search ? "Không tìm thấy người dùng nào." : "Chưa có người dùng nào."), pager], {
        tools: form,
        flush: true,
      }),
    ],
  };
}
