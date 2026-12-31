// SPDX-License-Identifier: Apache-2.0
import { go, open } from "../../../shared/js/app/router.js";
import { h } from "../../../shared/js/components/dom.js";
import { notice } from "../../../shared/js/components/notice.js";
import { drawPerson } from "../../../shared/js/layout/account.js";
import { countInMenu, drawFrame, drawMenu } from "../../../shared/js/layout/frame.js";
import { drawBell } from "../components/bell.js";
import { countWaiting } from "../pages/waiting.js";
import { memorySource } from "../services/memory.js";
import { memoryForm } from "../services/memoryform.js";
import { readFrom } from "../services/rows.js";
import { BASE } from "../../../shared/js/utils/site.js";
import { allHold } from "../utils/conditions.js";
import { ledger } from "../utils/ledger.js";
import { Model } from "../utils/model.js";
import { castOf, keptTables } from "../utils/samples.js";
import { openForm } from "./openform.js";
import { routesOf, WAITING } from "./routes.js";

const NO_RIGHTS = "Vai trò này chưa được cấp quyền trên bảng nào nên không thấy gì khi mở ứng dụng.";

const tell = (message) => parent.postMessage(message, location.origin);

// Mở đúng màn hình hoặc mẫu in mà người soạn vừa bấm xem thử
function placeOf(model, tables, { path, table, print }) {
  if (!print) {
    return path;
  }
  const entity = model.entity(table);
  const { when = null } = entity.prints.find((item) => item.name === print) ?? {};
  const row = when && tables[table].find((item) => entity.can("read", item) && allHold(when, { me: model.person.id, kindOf: (name) => entity.kindAt(name), valueOf: (name) => item[name] ?? null }));
  return row ? `${entity.path(row.id)}/in/${print}` : entity.path();
}

// Người chưa đăng nhập chỉ thấy biểu mẫu công khai, không có menu và tài khoản
function startForm(data, table, tables, samples) {
  const forms = data.entities.flatMap(({ form }) => form ?? []);
  const form = forms.find((item) => item.name === table) ?? forms[0];
  tell({ people: forms.map(({ name: id, title: name }) => ({ id, name })), person: form.name });
  const cast = castOf(data.roles.map((item) => item.name));
  const { full: model } = new Model(data, { sub: null, realm_access: { roles: [] } });
  const kept = keptTables(model.entities, tables ?? {}, samples, Date.now(), cast);
  ledger(model, kept, null, cast).fill();
  tell({ tables: kept });
  document.getElementById("sidebar").hidden = true;
  const { src } = document.getElementById("brand-logo");
  document.querySelector(".topbar").classList.add("public-top");
  document.querySelector(".topbar").replaceChildren(h("img", { src, alt: "" }), h("strong", { class: "brand-name" }, data.title));
  document.getElementById("main").classList.add("public");
  history.replaceState(null, "", `${BASE}gui/${form.name}`);
  openForm({ title: data.title, form, source: memoryForm(data, form, kept, (changed) => tell({ tables: changed }), cast), place: "saigonos.xem-thu" });
}

function start({ model: data, role, person, tables, samples, logo, visit }) {
  drawFrame();
  document.documentElement.dataset.color = data.color;
  document.getElementById("brand-name").textContent = data.title;
  if (logo) {
    document.getElementById("brand-logo").src = URL.createObjectURL(logo);
  }
  if (!role) {
    startForm(data, person, tables, samples);
    return;
  }
  const cast = castOf(data.roles.map((item) => item.name));
  const peers = cast.filter((item) => item.roles.includes(role.name));
  const me = peers.find((item) => item.id === person) ?? peers[0];
  tell({ people: peers.map(({ id, full_name: name, unit }) => ({ id, name, unit })), person: me.id });
  drawPerson(me.full_name, role.description);
  const model = new Model(data, { sub: me.id, preferred_username: me.full_name, unit: me.unit, realm_access: { roles: [role.name] } });
  const kept = keptTables(model.full.entities, tables ?? {}, samples, Date.now(), cast);
  ledger(model.full, kept, null, cast).fill();
  tell({ tables: kept });
  const { items, find, home } = routesOf(model);
  let refresh = null;
  const count = () => {
    refresh?.();
    return model.flows().length > 0 && countWaiting(model).then((total) => countInMenu(WAITING, total));
  };
  readFrom(
    memorySource(
      model,
      kept,
      (changed) => {
        tell({ tables: changed });
        count();
      },
      cast,
    ),
  );
  if (items.length === 0) {
    document.getElementById("main").replaceChildren(notice("warning", NO_RIGHTS));
    return;
  }
  if (model.tells) {
    refresh = drawBell(go);
  }
  if (visit) {
    history.replaceState(null, "", `${BASE}${placeOf(model, kept, visit)}`);
  }
  open({
    name: model.title,
    home: home ?? items[0].path,
    find,
    menu(current) {
      drawMenu(null, items, current);
      count();
    },
  });
}

window.addEventListener("message", function listen({ origin, source, data }) {
  if (origin === location.origin && source === parent && data.model) {
    window.removeEventListener("message", listen);
    start(data);
  }
});
tell({ ready: true });
