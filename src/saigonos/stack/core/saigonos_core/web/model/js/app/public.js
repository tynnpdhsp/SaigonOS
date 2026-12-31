// SPDX-License-Identifier: Apache-2.0
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { BASE, CLIENT } from "../../../shared/js/utils/site.js";
import { publicSource } from "../services/public.js";
import { openForm, tableIn } from "./openform.js";

const main = document.getElementById("main");
const title = document.getElementById("brand-name").textContent;

async function start() {
  const table = tableIn(location.pathname.slice(BASE.length));
  if (!table) {
    main.replaceChildren(notice("error", "Không tìm thấy trang này."));
    return;
  }
  try {
    const source = publicSource(CLIENT, table);
    await openForm({ title, form: await source.open(), source, place: `saigonos.${CLIENT}.gui` });
  } catch (error) {
    main.replaceChildren(notice("error", error.message), button("Thử lại", start, { kind: "secondary" }));
  }
}

start();
