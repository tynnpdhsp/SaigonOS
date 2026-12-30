// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { fullName } from "../../../shared/js/utils/format.js";
import { changeRoles, holdersOf, roleOf, users } from "../services/keycloak.js";
import { unitOf } from "../utils/people.js";

const SHOWN = 30;
const FOUND = 8;
const PAUSE = 250;

function askPerson(role, holders, add) {
  let timer = null;
  let asking = new AbortController();
  const results = h("ul", { class: "people" });
  const problem = h("div");
  const input = h("input", { id: "tim-nguoi", type: "search", placeholder: "Tên, email hoặc tên đăng nhập", autocomplete: "off", oninput: later });

  async function search() {
    asking.abort();
    asking = new AbortController();
    const { signal } = asking;
    try {
      const found = await users(input.value.trim(), 0, FOUND, signal);
      results.replaceChildren(...(found.length > 0 ? found.map(person) : [h("li", { class: "empty" }, "Không tìm thấy người dùng nào.")]));
    } catch (error) {
      if (error.name !== "AbortError") {
        problem.replaceChildren(notice("error", error.message));
      }
    }
  }

  function later() {
    clearTimeout(timer);
    timer = setTimeout(search, PAUSE);
  }

  function person(item) {
    const known = holders.some((holder) => holder.id === item.id);
    const act = async (event) => {
      event.target.disabled = true;
      try {
        await add(item);
        search();
      } catch (error) {
        problem.replaceChildren(notice("error", error.message));
      }
    };
    return h(
      "li",
      {},
      h("div", {}, h("div", { class: "cell-main" }, fullName(item)), h("div", { class: "cell-sub" }, [item.username, unitOf(item), item.email].filter(Boolean).join(", "))),
      button(known ? "Đã có" : "Thêm", act, { kind: "secondary", disabled: known }),
    );
  }

  const box = h(
    "dialog",
    { class: "dialog", "aria-labelledby": "dialog-title" },
    h("h2", { id: "dialog-title" }, `Thêm người vào vai trò ${role.description}`),
    problem,
    h("label", { for: "tim-nguoi", class: "field-label" }, "Tìm người dùng"),
    input,
    results,
    h("div", { class: "actions actions-end dialog-actions" }, h("button", { type: "button", class: "button", onclick: () => box.close() }, "Xong")),
  );
  box.onclose = () => {
    asking.abort();
    box.remove();
  };
  document.body.append(box);
  box.showModal();
  search();
}

export function membersPanel(app, signal) {
  const result = h("div");

  function group(role) {
    let holders = [];
    let more = false;
    const people = h("div", { class: "tags holders" }, h("span", { class: "muted" }, "Đang tải…"));

    function draw() {
      const shown = holders.slice(0, SHOWN).map((item) =>
        h(
          "span",
          { class: "holder" },
          fullName(item),
          h("button", { type: "button", class: "icon-button", "aria-label": `Gỡ ${fullName(item)} khỏi vai trò ${role.description}`, onclick: () => change(item, false).catch(fail) }, icon("close")),
        ),
      );
      people.replaceChildren(...(shown.length > 0 ? shown : [h("span", { class: "muted" }, "Chưa có ai.")]), ...(more ? [h("span", { class: "muted" }, "Và nhiều người khác, xem ở trang Người dùng.")] : []));
    }

    async function change(item, given) {
      const known = await roleOf(role.name);
      await changeRoles(item.id, given ? [known] : [], given ? [] : [known]);
      holders = given ? [...holders, item] : holders.filter((holder) => holder.id !== item.id);
      draw();
      result.replaceChildren(notice("success", `Đã ${given ? "thêm" : "gỡ"} ${fullName(item)} ${given ? "vào" : "khỏi"} vai trò ${role.description}. Thay đổi có hiệu lực sau tối đa 1 phút.`));
    }

    const fail = (error) => error.name !== "AbortError" && result.replaceChildren(notice("error", error.message));
    holdersOf(role.name, SHOWN + 1, signal)
      .then((found) => {
        holders = found;
        more = found.length > SHOWN;
        draw();
      })
      .catch(fail);
    return h(
      "li",
      { class: "role-group" },
      h("div", { class: "role-head" }, h("div", {}, h("div", { class: "role-title" }, role.description), h("div", { class: "cell-sub" }, role.name)), button("Thêm người", () => askPerson(role, holders, (item) => change(item, true)), { kind: "secondary", symbol: "plus" })),
      people,
    );
  }

  const body = app.roles.length > 0 ? h("ul", { class: "role-groups" }, app.roles.map(group)) : h("p", { class: "empty" }, "Ứng dụng không có vai trò riêng.");
  return panel("Vai trò và người dùng", [result, body]);
}
