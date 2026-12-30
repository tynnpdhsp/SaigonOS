// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { labeled, textInput } from "../../../shared/js/components/labeled.js";
import { live } from "../../../shared/js/components/morph.js";
import { loginFrom, namesOf, newPassword, wrongIn } from "../utils/people.js";

const FIELDS = ["name", "username", "email"];

export function accountForm({ start, units, fixed = false }) {
  const values = { name: "", username: "", email: "", unit: "", password: fixed ? "" : newPassword(), ...start };
  let typedLogin = Boolean(values.username);
  let wrong = {};

  function set(key, typed) {
    values[key] = typed;
    if (key === "username") {
      typedLogin = typed !== "";
    }
    if (key === "name" && !typedLogin) {
      values.username = loginFrom(typed);
    }
    if (wrong[key]) {
      wrong = { ...wrong, [key]: null };
    }
    view.refresh();
  }

  const input = (key, more) => textInput(`tai-khoan-${key}`, values[key], (typed) => set(key, typed), { "aria-invalid": wrong[key] ? "true" : null, ...more });
  const view = live(() =>
    h(
      "div",
      { class: "fields" },
      labeled("tai-khoan-name", "Họ và tên", input("name", { maxlength: "200", placeholder: "Ví dụ: Nguyễn Văn An" }), { needed: true, problem: wrong.name }),
      labeled("tai-khoan-username", "Tên đăng nhập", input("username", { maxlength: "100", autocapitalize: "none", disabled: fixed }), {
        needed: !fixed,
        problem: wrong.username,
        hint: fixed ? "Tên đăng nhập giữ nguyên sau khi tạo." : null,
      }),
      labeled("tai-khoan-email", "Email", input("email", { type: "email", maxlength: "200" }), {
        problem: wrong.email,
        hint: fixed ? null : "Bỏ trống thì người dùng tự nhập ở lần đăng nhập đầu tiên.",
      }),
      labeled("tai-khoan-unit", "Đơn vị", h("span", { class: "with-list" }, input("unit", { maxlength: "255", list: "cac-don-vi", placeholder: "Ví dụ: Phòng Hành chính" }), h("datalist", { id: "cac-don-vi" }, units.map((unit) => h("option", { value: unit })))), {
        hint: "Dùng để cấp quyền theo đơn vị. Hãy chọn lại tên đã có để mọi người cùng đơn vị có tên giống nhau.",
      }),
      fixed ? null : labeled("tai-khoan-password", "Mật khẩu lần đầu", input("password", { maxlength: "100" }), { needed: true, hint: "Người dùng phải đổi mật khẩu này ở lần đăng nhập đầu tiên." }),
    ),
  );

  function read() {
    const typed = Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value.trim()]));
    wrong = wrongIn(typed);
    document.activeElement?.blur();
    view.refresh();
    const first = FIELDS.find((key) => wrong[key]);
    if (first) {
      document.getElementById(`tai-khoan-${first}`).focus();
      return null;
    }
    return { person: { ...namesOf(typed.name), username: typed.username, email: typed.email }, unit: typed.unit, password: values.password };
  }

  return { node: view.node, read };
}
