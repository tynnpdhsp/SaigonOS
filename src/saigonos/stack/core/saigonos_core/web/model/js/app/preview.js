// SPDX-License-Identifier: Apache-2.0
import { open } from "../../../shared/js/app/router.js";
import { notice } from "../../../shared/js/components/notice.js";
import { drawPerson } from "../../../shared/js/layout/account.js";
import { drawFrame, drawMenu } from "../../../shared/js/layout/frame.js";
import { memorySource } from "../services/memory.js";
import { readFrom } from "../services/rows.js";
import { ledger } from "../utils/ledger.js";
import { Model } from "../utils/model.js";
import { CROWD, keptTables, ME } from "../utils/samples.js";
import { routesOf } from "./routes.js";

const NO_RIGHTS = "Vai trò này chưa được cấp quyền trên bảng nào nên không thấy gì khi mở ứng dụng.";

const tell = (message) => parent.postMessage(message, location.origin);

function start({ model: data, role, tables, samples }) {
  drawFrame();
  document.getElementById("brand-name").textContent = data.title;
  drawPerson(ME.name, role.description);
  const model = new Model(data, { sub: ME.id, name: ME.name, preferred_username: ME.name, unit: ME.unit, realm_access: { roles: [role.name] } });
  const kept = keptTables(model.entities, tables ?? {}, samples);
  ledger(model, kept, null, CROWD).fill();
  tell({ tables: kept });
  readFrom(memorySource(model, kept, (changed) => tell({ tables: changed }), CROWD));
  const { items, find } = routesOf(model);
  if (items.length === 0) {
    document.getElementById("main").replaceChildren(notice("warning", NO_RIGHTS));
    return;
  }
  open({ name: model.title, home: items[0].path, find, menu: (current) => drawMenu(null, items, current) });
}

window.addEventListener("message", function listen({ origin, source, data }) {
  if (origin === location.origin && source === parent && data.model) {
    window.removeEventListener("message", listen);
    start(data);
  }
});
tell({ ready: true });
