// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button, outside } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { facts, panel, tag } from "../../../shared/js/components/panel.js";
import { api } from "../../../shared/js/services/api.js";
import { changeRoles, roleOf, rolesOf, userOf } from "../services/keycloak.js";
import { fullName } from "../../../shared/js/utils/format.js";

function choice(role, chosen) {
  return h(
    "label",
    { class: "choice" },
    h("input", { type: "checkbox", value: role.name, checked: chosen }),
    h("span", {}, h("span", { class: "choice-name" }, role.name), h("span", { class: "choice-text" }, role.description)),
  );
}

export async function userPage({ params: [id], signal }) {
  const [apps, person, assigned] = await Promise.all([
    api("apps", { signal }),
    userOf(id, signal),
    rolesOf(id, signal),
  ]);
  let mine = new Set(assigned.map((role) => role.name));
  const admin = mine.has("admin");
  const withRoles = apps.filter((app) => app.roles.length > 0);
  const result = h("div");
  const save = button("Lưu thay đổi", () => store().catch((error) => result.replaceChildren(notice("error", error.message))), {
    disabled: true,
  });
  const form = h(
    "form",
    { class: "role-form", onchange: () => (save.disabled = changes().length === 0) },
    withRoles.map((app) =>
      panel(
        app.title,
        h("div", { class: "choices" }, app.roles.map((role) => choice(role, mine.has(role.name)))),
        { tools: app.installed ? null : tag("Đã gỡ", "gray") },
      ),
    ),
  );

  function changes() {
    return [...form.querySelectorAll("input")].filter((input) => input.checked !== mine.has(input.value));
  }

  async function store() {
    const changed = changes();
    save.disabled = true;
    const roles = await Promise.all(changed.map((input) => roleOf(input.value)));
    const added = roles.filter((_, index) => changed[index].checked);
    const removed = roles.filter((_, index) => !changed[index].checked);
    try {
      await changeRoles(id, added, removed);
    } finally {
      mine = new Set((await rolesOf(id, signal)).map((role) => role.name));
      save.disabled = changes().length === 0;
    }
    result.replaceChildren(notice("success", "Đã lưu vai trò của người dùng. Thay đổi có hiệu lực sau tối đa 1 phút."));
  }

  return {
    title: fullName(person),
    text: person.username,
    back: ["nguoi-dung", "Người dùng"],
    tools: [outside(`/auth/admin/saigonos/console/#/saigonos/users/${id}/settings`, "Mở ở Keycloak", "button button-secondary")],
    content: [
      panel(
        "Tài khoản",
        facts([
          ["Tên đăng nhập", person.username],
          ["Email", person.email ?? "Chưa có"],
          ["Trạng thái", person.enabled ? tag("Đang bật", "green") : tag("Đã tắt", "gray")],
          ["Quyền quản trị", admin ? tag("Quản trị viên", "gold") : "Không"],
        ]),
      ),
      withRoles.length > 0 ? form : notice("info", "Chưa có ứng dụng nào có vai trò để chọn."),
      result,
      withRoles.length > 0 ? h("div", { class: "actions" }, save) : null,
    ],
  };
}
