// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { moment } from "../../../shared/js/utils/format.js";
import { dueLine, isLate } from "../utils/due.js";
import { STATE } from "../utils/flow.js";
import { alias } from "../utils/model.js";
import { actionDialog, passDialog, saidAfter } from "./action.js";

const NO_ONE = "Chưa có ai xử lý được bước này. Hãy báo quản trị viên kiểm tra vai trò và đơn vị của người dùng.";
const SYSTEM = "Hệ thống";

export const stateTag = (entity, row) => {
  const state = entity.flow.state(row[STATE]);
  return tag(state?.title ?? row[STATE], state?.color ?? "gray");
};

export const readerOf = (entity, row) => ({
  me: entity.person.id,
  kindOf: (path) => entity.kindAt(path),
  valueOf: (path) => {
    const [name, inside] = path.split(".");
    return inside ? (row[alias(entity.field(name))]?.[inside] ?? null) : (row[name] ?? null);
  },
});

function stepBar(entity, row, steps) {
  const line = entity.flow.line(steps, row[STATE], readerOf(entity, row));
  return h(
    "ol",
    { class: "stepbar", "aria-label": "Các bước xử lý" },
    line.map(({ state, done, current }) => h("li", { class: current ? `current ${state.color}` : done ? "done" : null, "aria-current": current ? "step" : null }, state.title)),
  );
}

function voteLine({ action, needed, able, done }, flow) {
  const { title } = flow.action(action);
  const names = done.length > 0 ? `: ${done.join(", ")}` : "";
  const short = able < needed ? ` Chỉ có ${able} người đủ điều kiện, hãy báo quản trị viên.` : "";
  return `${title}: đã có ${done.length} trong ${needed} người${names}.${short}`;
}

function situation(entity, row, { waiting, votes, actions }) {
  const state = entity.flow.state(row[STATE]);
  if (state?.end) {
    return [h("p", {}, `Xong lúc ${moment(row.state_at)}.`)];
  }
  const mine = actions.some(({ name }) => !entity.flow.action(name).side);
  const others = mine ? waiting.filter((name) => name !== entity.person.name) : waiting;
  return [
    mine ? h("p", { class: "flow-mine" }, "Đang chờ bạn xử lý.") : null,
    others.length > 0 ? h("p", {}, `${mine ? "Cùng chờ" : "Đang chờ"}: ${others.join(", ")}.`) : null,
    waiting.length === 0 && !mine ? h("p", { class: "field-problem" }, NO_ONE) : null,
    ...votes.map((vote) => h("p", {}, voteLine(vote, entity.flow))),
    row.due_at ? h("p", { class: isLate(row.due_at) ? "field-problem" : null }, dueLine(row.due_at)) : null,
  ];
}

export function flowPanel({ model, entity, id, go }, row, turns, steps) {
  const { flow } = entity;

  async function press(action, person) {
    const found = await actionDialog(model, entity, row, action, person);
    if (found) {
      go(entity.path(id), saidAfter(entity, action, found.value));
    }
  }

  async function handOver() {
    const found = await passDialog(entity, row);
    if (found) {
      go(entity.path(id), `Đã chuyển cho ${found.value} xử lý.`);
    }
  }

  const buttons = turns.actions.map(({ name, person, person_name: other }) => {
    const action = flow.action(name);
    return button(other ? `${action.title} thay ${other}` : action.title, () => press(action, person), { kind: action.style === "danger" ? "danger-line" : action.style });
  });
  return h(
    "section",
    { class: "panel flow", "aria-label": "Trạng thái xử lý" },
    h("div", { class: "flow-head" }, h("div", { class: "flow-state" }, stateTag(entity, row), h("div", {}, situation(entity, row, turns))), h("div", { class: "flow-actions" }, buttons, turns.may_pass ? button("Chuyển người xử lý", handOver, { kind: "secondary" }) : null)),
    stepBar(entity, row, steps),
  );
}

function stepItem({ at, title, to_title: target, actor, on_behalf: other, note }) {
  const doer = actor ?? SYSTEM;
  return h(
    "li",
    { class: "event" },
    h("p", {}, `${moment(at)}, ${other ? `${doer} thay ${other}` : doer}: `, h("strong", {}, title), target ? `, chuyển sang ${target}` : null),
    note ? h("p", { class: "event-note" }, note) : null,
  );
}

export function stepsPanel(row, steps) {
  const first = { at: row.created_at, title: "Tạo", actor: row.owner_name };
  return panel("Quá trình xử lý", h("ol", { class: "events steps" }, [...steps.toReversed(), first].map(stepItem)));
}
