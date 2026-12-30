// SPDX-License-Identifier: Apache-2.0
import { confirm } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { button, outside } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { facts, panel, tag } from "../../../shared/js/components/panel.js";
import { api } from "../../../shared/js/services/api.js";
import { signedIn } from "../../../shared/js/services/auth.js";
import { fullName } from "../../../shared/js/utils/format.js";
import { accountForm } from "../components/accountform.js";
import { askPassword, withPassword } from "../components/password.js";
import { allowUser, changeRoles, roleOf, rolesOf, saveUser, setPassword, userOf } from "../services/keycloak.js";
import { knownUnits } from "../services/units.js";
import { unitOf } from "../utils/people.js";

const SOON = "Thay đổi có hiệu lực sau tối đa 1 phút.";

function choice(role, chosen) {
  return h(
    "label",
    { class: "choice" },
    h("input", { type: "checkbox", value: role.name, checked: chosen }),
    h("span", {}, h("span", { class: "choice-name" }, role.description), h("span", { class: "choice-text" }, role.name)),
  );
}

function accountPanel({ person, admin, signal, go }) {
  const result = h("div");
  const body = h("div");
  const fail = (error) => error.name !== "AbortError" && result.replaceChildren(notice("error", error.message));
  const reload = (message) => go(`nguoi-dung/${person.id}`, message);
  const own = person.id === signedIn();

  async function password() {
    const given = await askPassword(fullName(person), (typed, temporary) => setPassword(person.id, typed, temporary));
    if (given) {
      result.replaceChildren(notice("success", withPassword("Mật khẩu mới là ", given, ". Hãy chép lại và gửi cho người dùng.")));
    }
  }

  async function lock() {
    const text = "Người này bị đăng xuất và không đăng nhập được nữa. Dữ liệu đã nhập và các vai trò được giữ nguyên.";
    if (!person.enabled || (await confirm({ title: `Khóa tài khoản của ${fullName(person)}?`, text, action: "Khóa tài khoản", cancel: "Không khóa" }))) {
      await allowUser(person, !person.enabled);
      reload(person.enabled ? "Đã khóa tài khoản." : "Đã mở khóa tài khoản.");
    }
  }

  function show() {
    body.replaceChildren(
      facts([
        ["Tên đăng nhập", person.username],
        ["Đơn vị", unitOf(person) || "Chưa có"],
        ["Email", person.email || "Chưa có"],
        ["Trạng thái", person.enabled ? tag("Đang dùng", "green") : tag("Đã khóa", "gray")],
        ["Quyền quản trị", admin ? tag("Quản trị viên", "gold") : "Không"],
      ]),
      h(
        "div",
        { class: "actions account-actions" },
        button("Sửa thông tin", () => edit().catch(fail), { kind: "secondary" }),
        button("Đặt lại mật khẩu", () => password().catch(fail), { kind: "secondary" }),
        own ? null : button(person.enabled ? "Khóa tài khoản" : "Mở khóa tài khoản", () => lock().catch(fail), { kind: person.enabled ? "danger-line" : "secondary" }),
      ),
    );
  }

  async function edit() {
    result.replaceChildren();
    const start = { name: fullName(person), username: person.username, email: person.email ?? "", unit: unitOf(person) };
    const form = accountForm({ start, units: await knownUnits(signal), fixed: true });

    async function submit(event) {
      event.preventDefault();
      const typed = form.read();
      if (typed) {
        const { lastName, firstName, email } = typed.person;
        const names = fullName({ lastName, firstName }) === fullName(person) ? {} : { lastName, firstName };
        await saveUser({ ...person, ...names, email, attributes: { ...person.attributes, unit: typed.unit ? [typed.unit] : [] } });
        reload(`Đã lưu thông tin. ${SOON}`);
      }
    }

    body.replaceChildren(
      h(
        "form",
        { novalidate: true, onsubmit: (event) => submit(event).catch(fail) },
        form.node,
        h("div", { class: "actions account-actions" }, h("button", { type: "submit", class: "button" }, "Lưu thông tin"), button("Hủy", show, { kind: "secondary" })),
      ),
    );
  }

  show();
  return panel("Tài khoản", [result, body]);
}

export async function userPage({ params: [id], signal, go }) {
  const [apps, person, assigned] = await Promise.all([api("apps", { signal }), userOf(id, signal), rolesOf(id, signal)]);
  let mine = new Set(assigned.map((role) => role.name));
  const withRoles = apps.filter((app) => app.roles.length > 0);
  const result = h("div");
  const save = button("Lưu vai trò", () => store().catch((error) => result.replaceChildren(notice("error", error.message))), { disabled: true });
  const form = h(
    "form",
    { class: "role-form", onchange: () => (save.disabled = changes().length === 0) },
    withRoles.map((app) =>
      panel(
        `Vai trò ở ${app.title}`,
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
    result.replaceChildren(notice("success", `Đã lưu vai trò của người dùng. ${SOON}`));
  }

  return {
    title: fullName(person),
    text: person.username,
    back: ["nguoi-dung", "Người dùng"],
    tools: [outside(`/auth/admin/saigonos/console/#/saigonos/users/${id}/settings`, "Mở ở Keycloak", "button button-secondary")],
    content: [
      accountPanel({ person, admin: mine.has("admin"), signal, go }),
      withRoles.length > 0 ? form : notice("info", "Chưa có ứng dụng nào có vai trò để chọn."),
      result,
      withRoles.length > 0 ? h("div", { class: "actions" }, save) : null,
    ],
  };
}
