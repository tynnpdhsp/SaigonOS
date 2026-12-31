// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { moment } from "../../../shared/js/utils/format.js";
import { inner } from "../../../shared/js/utils/names.js";
import { historyOf, listRows } from "../services/rows.js";
import { cellText } from "../utils/cells.js";
import { alias, nameOf } from "../utils/model.js";

const LONGEST = 120;
const DONE = { INSERT: "Thêm dòng", UPDATE: "Sửa", DELETE: "Xóa dòng", RESTORE: "Khôi phục dòng" };
const SYSTEM = "Hệ thống";

const shortened = (text) => (text.length > LONGEST ? `${text.slice(0, LONGEST).trimEnd()}…` : text);

async function linkedNames(model, entity, events, signal) {
  const names = new Map();
  for (const field of entity.fields.filter((item) => item.entity && model.entity(item.entity).can("read"))) {
    const ids = [...new Set(events.flatMap(({ changes }) => (changes?.[field.name] ?? []).flat()).filter((id) => id !== null))];
    if (ids.length > 0) {
      const { rows } = await listRows(model, model.entity(field.entity), { filters: [["id", "in", ids]], size: ids.length }, signal);
      rows.forEach((row) => names.set(`${field.name}:${row.id}`, row));
    }
  }
  return names;
}

function changeItem(model, entity, names, [key, values]) {
  const field = entity.fields.find((item) => item.name === key || nameOf(item) === key);
  if (!field) {
    return null;
  }
  const [before, after] = values.map((value) => {
    const linked = [value ?? []].flat().map((id) => names.get(`${field.name}:${id}`)).filter(Boolean);
    const row = { [key]: value, [field.name]: value, [alias(field)]: linked };
    const text = cellText(model, field, row);
    return text === null ? h("span", { class: "muted" }, "để trống") : shortened(text);
  });
  return h("li", {}, h("strong", {}, `${field.title}: `), before, " đổi thành ", after);
}

function eventItem(model, entity, names, { at, actor, operation, changes }) {
  return h(
    "li",
    { class: "event" },
    h("p", {}, `${moment(at)}, ${actor ?? SYSTEM}: ${inner(DONE[operation])}`),
    changes ? h("ul", {}, Object.entries(changes).map((change) => changeItem(model, entity, names, change))) : null,
  );
}

export function historyPanel(model, entity, id, signal) {
  const place = h("div");
  const opener = button("Xem lịch sử thay đổi", show, { kind: "secondary" });
  place.append(opener);

  async function show() {
    opener.disabled = true;
    try {
      const events = await historyOf(entity, id, signal);
      const names = await linkedNames(model, entity, events, signal);
      place.replaceChildren(panel("Lịch sử thay đổi", events.length > 0 ? h("ol", { class: "events" }, events.map((event) => eventItem(model, entity, names, event))) : h("p", { class: "empty" }, "Chưa có thay đổi nào.")));
    } catch (error) {
      if (error.name !== "AbortError") {
        place.replaceChildren(notice("error", error.message), opener);
        opener.disabled = false;
      }
    }
  }
  return place;
}
