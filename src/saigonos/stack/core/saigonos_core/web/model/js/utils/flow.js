// SPDX-License-Identifier: Apache-2.0
import { allHold } from "./conditions.js";

export const STATE = "state";

export class Flow {
  constructor({ states, actions }) {
    this.states = states;
    this.actions = actions;
    this.field = { name: STATE, title: "Trạng thái", type: "choice", required: true, choices: states.map(({ name, title, color }) => ({ value: name, title, color })) };
  }

  get first() {
    return this.states[0];
  }

  state(name) {
    return this.states.find((state) => state.name === name);
  }

  action(name) {
    return this.actions.find((action) => action.name === name && action.by.length > 0);
  }

  concerns({ roles }) {
    return this.actions.some((action) => action.by.some((doer) => doer.person || doer.roles.some((role) => roles.has(role))));
  }

  // Hành động mà người tạo thường chọn ngay sau khi lưu, ví dụ Gửi duyệt
  sending(state) {
    return this.actions.find((action) => action.from.includes(state) && !action.side && action.fields.length + action.optional.length === 0 && action.note !== "required" && action.by.some((doer) => doer.own));
  }

  // Các trạng thái đã qua, trạng thái hiện tại rồi tới đường đi thường gặp cho tới lúc kết thúc
  line(steps, current, reader) {
    const passed = [this.first.name];
    for (const { to_state: next } of steps.filter((step) => step.to_state)) {
      const at = passed.indexOf(next);
      if (at >= 0) {
        passed.length = at;
      }
      passed.push(next);
    }
    if (passed.at(-1) !== current) {
      passed.push(current);
    }
    const names = [...passed];
    for (let next = this.usual(names, reader); next; next = this.usual(names, reader)) {
      names.push(next.to);
    }
    return names
      .map((name, index) => ({ state: this.state(name), done: index < passed.length - 1, current: index === passed.length - 1 }))
      .filter(({ state }) => state);
  }

  usual(names, reader) {
    return this.actions.find((action) => !action.side && action.style !== "danger" && action.from.includes(names.at(-1)) && !names.includes(action.to) && allHold(action.when, reader));
  }
}

function reached(doer, action, row, hat, entity, presser) {
  if (doer.own) {
    return hat.id === row.owner;
  }
  if (!action.owner_too && row.owner !== null && (hat.id === row.owner || presser === row.owner)) {
    return false;
  }
  if (doer.person) {
    const named = row[doer.person] ?? null;
    return entity.field(doer.person).many ? (named ?? []).includes(hat.id) : named === hat.id;
  }
  return doer.roles.some((role) => hat.roles.has(role)) && (!doer.unit || (Boolean(hat.unit) && hat.unit === row.owner_unit));
}

export const mayDo = (entity, action, row, hat, presser = null) => action.from.includes(row[STATE]) && action.by.some((doer) => reached(doer, action, row, hat, entity, presser));
