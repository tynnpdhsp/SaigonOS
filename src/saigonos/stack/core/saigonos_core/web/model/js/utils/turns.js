// SPDX-License-Identifier: Apache-2.0
import { allHold } from "./conditions.js";
import { mayDo, STATE } from "./flow.js";
import { DAY, HOUR, today } from "./moments.js";

const LOST = "Không tìm thấy dữ liệu này. Dữ liệu đã bị xóa hoặc tài khoản không được xem.";
const STALE = "Dữ liệu này vừa được sửa hoặc xóa ở nơi khác. Hãy mở lại trang rồi làm lại.";
const REMAINDER = "~";
const EVERYONE = "all";
const ORDER = new Intl.Collator("vi");

export const logOf = (tables) => (tables[REMAINDER] ??= { steps: [], handed: [], delegations: [], notices: [], comments: [], deleted: [] });

export function dueOf(entity, row) {
  const deadline = entity.flow?.state(row[STATE])?.deadline;
  if (!deadline) {
    return null;
  }
  if (deadline.field) {
    const value = row[deadline.field] ?? null;
    return value && value.length === 10 ? `${value}T23:59:59+07:00` : value;
  }
  const length = deadline.unit === "hours" ? HOUR : DAY;
  return new Date(Date.parse(row.state_at) + deadline.after * length).toISOString();
}

export function turns({ model, tables, refuse, crowd, readerOf, change }) {
  const me = model.person;
  const log = () => logOf(tables);
  const nameOf = (id) => crowd.find((person) => person.id === id)?.full_name ?? (id === me.id ? me.name : null);
  const namesOf = (ids) => ids.map(nameOf).sort(ORDER.compare);
  const here = (entity, row) => (item) => item.table === entity.name && item.row === row.id && item.since === row.state_at;
  const handedTo = (entity, row, id) => log().handed.findLast((item) => here(entity, row)(item) && item.giver === id && !item.ended)?.receiver ?? null;
  const voters = (entity, row, action) => log().steps.filter((step) => here(entity, row)(step) && step.action === action.name).map((step) => step.on_behalf ?? step.actor);
  const polled = (entity, row, id) => entity.flow.actions.some((action) => action.votes && voters(entity, row, action).includes(id));
  const withRoles = (person) => ({ id: person.id, unit: person.unit, roles: new Set(person.roles ?? []) });
  const active = (item) => !item.ended && item.from_day <= today() && item.to_day >= today();

  function hats(entity, row) {
    const givers = log().delegations.filter((item) => item.receiver === me.id && active(item)).map((item) => item.giver);
    const own = [me, ...crowd.filter((person) => givers.includes(person.id)).map(withRoles)].filter((hat) => handedTo(entity, row, hat.id) === null);
    const handed = log().handed.filter((item) => here(entity, row)(item) && item.receiver === me.id && !item.ended).map((item) => item.giver);
    return [...own, ...crowd.filter((person) => handed.includes(person.id)).map(withRoles)];
  }

  function possible(entity, row, people, pressing) {
    const actions = entity.flow.actions.filter((action) => action.by.length > 0);
    return actions.flatMap((action) =>
      people
        .filter((hat) => mayDo(entity, action, row, hat, pressing ? me.id : null) && !(action.votes && voters(entity, row, action).includes(hat.id)))
        .map((hat) => ({ action, person: hat.id, fits: allHold(action.when, readerOf(entity, row)), side: action.side || polled(entity, row, hat.id) })),
    );
  }

  const moves = (entity, row) => possible(entity, row, hats(entity, row), true).sort((first, second) => (second.person === me.id) - (first.person === me.id));
  const doers = (entity, row) => possible(entity, row, crowd.map(withRoles), false).map((item) => ({ ...item, acting: handedTo(entity, row, item.person) ?? item.person }));
  const waiting = (entity, row) => [...new Set(doers(entity, row).filter(({ fits, side }) => fits && !side).map(({ acting }) => acting))];

  function tell(people, title, body, entity, row) {
    for (const to of people.filter((id) => id !== me.id)) {
      log().notices.unshift({ id: `tin-${log().notices.length + 1}`, to, title, body, link: entity.path(row.id), created_at: new Date().toISOString(), read_at: null });
    }
  }

  function entered(entity, row, note = null) {
    const { title } = entity.flow.state(row[STATE]);
    const label = entity.nameOf(row);
    const said = note ? `\nÝ kiến: ${note}` : "";
    const people = waiting(entity, row);
    const deputies = log().delegations.filter((item) => people.includes(item.giver) && active(item) && item.receiver !== row.owner).map((item) => item.receiver);
    tell([...new Set([...people, ...deputies])], `${label} đang chờ bạn xử lý`, `${entity.title} của ${row.owner_name} đang ở trạng thái ${title}.${said}`, entity, row);
    if (!people.includes(row.owner)) {
      tell([row.owner], `${label} đã chuyển sang ${title}`, `Người thực hiện: ${me.name}.${said}`, entity, row);
    }
  }

  function record(entity, row, step) {
    log().steps.push({ table: entity.name, row: row.id, since: row.state_at, from_title: entity.flow.state(row[STATE]).title, to_state: null, to_title: null, actor: me.id, on_behalf: null, note: null, at: new Date().toISOString(), ...step });
  }

  function act(entity, id, name, { seen, note = null, data: given = null, person = null }) {
    const data = given ?? {};
    const row = tables[entity.name].find((item) => item.id === id);
    const action = entity.flow.action(name);
    if (!row || !action) {
      refuse(404, "PT404", row ? "Không có hành động này trong quy trình." : LOST);
    }
    if (!action.from.includes(row[STATE])) {
      refuse(409, "PT409", `${entity.nameOf(row)} đang ở trạng thái ${entity.flow.state(row[STATE]).title} nên không còn chọn được ${action.title}. Hãy mở lại trang.`);
    }
    if (seen !== undefined && seen !== row.updated_at) {
      refuse(409, "PT409", STALE);
    }
    const mine = moves(entity, row).filter((item) => item.action === action && (person === null || item.person === person));
    if (mine.length === 0) {
      refuse(403, "PT403", `Bạn không được chọn ${action.title} cho dữ liệu này.`);
    }
    if (!mine.some(({ fits }) => fits)) {
      refuse(422, "PT422", `Dữ liệu này chưa đạt điều kiện để chọn ${action.title}.`);
    }
    const extra = Object.keys(data).find((key) => ![...action.fields, ...action.optional].includes(key));
    if (extra) {
      refuse(422, "PT422", `Không điền được trường ${extra} khi chọn ${action.title}.`);
    }
    const said = action.note === "none" ? null : note?.trim() || null;
    if (action.note === "required" && !said) {
      refuse(422, "PT422", `Hãy nhập ý kiến khi chọn ${action.title}.`);
    }
    const doer = mine[0].person;
    const done = [...voters(entity, row, action), doer];
    const left = doers(entity, row).filter((item) => item.action === action && !done.includes(item.person));
    const moving = action.votes === EVERYONE ? left.length === 0 : done.length >= (action.votes ?? 1);
    const old = { ...row };
    const target = moving ? { [STATE]: action.to, state_at: new Date(Math.max(Date.now(), Date.parse(row.state_at) + 1)).toISOString() } : {};
    const fresh = change(entity, id, { ...data, ...target });
    const missing = action.fields.map((field) => entity.field(field)).find((field) => (fresh[field.name] ?? null) === null && allHold(field.show_when, readerOf(entity, fresh)));
    if (missing) {
      refuse(400, "23502", `null value in column "${missing.name}" of relation "${entity.name}"`);
    }
    record(entity, old, { action: action.name, title: action.title, note: said, on_behalf: doer === me.id ? null : doer, ...(moving ? { to_state: action.to, to_title: entity.flow.state(action.to).title } : {}) });
    if (moving) {
      log().handed.filter((item) => item.table === entity.name && item.row === id).forEach((item) => (item.ended = true));
      entered(entity, fresh, said);
    }
    return { state: fresh[STATE], moved: moving };
  }

  // Hệ thống tự thực hiện một hành động, ví dụ trong một việc tự động
  function go(entity, id, name) {
    const row = tables[entity.name].find((item) => item.id === id);
    const action = entity.flow.actions.find((item) => item.name === name);
    if (!action.from.includes(row[STATE]) || !allHold(action.when, readerOf(entity, row))) {
      return;
    }
    const old = { ...row };
    const fresh = change(entity, id, { [STATE]: action.to, state_at: new Date(Math.max(Date.now(), Date.parse(row.state_at) + 1)).toISOString() });
    record(entity, old, { action: name, title: action.title, actor: null, to_state: action.to, to_title: entity.flow.state(action.to).title });
    entered(entity, fresh);
  }

  function pass(entity, id, receiver, note = null) {
    const row = tables[entity.name].find((item) => item.id === id);
    const mine = moves(entity, row).find(({ fits, side }) => fits && !side);
    if (!entity.flow.state(row[STATE]).handover || !mine) {
      refuse(403, "PT403", "Dữ liệu này không chờ bạn xử lý nên bạn không chuyển được cho người khác.");
    }
    if (!receiver || [me.id, mine.person, row.owner].includes(receiver)) {
      refuse(422, "PT422", "Hãy chọn người khác, không phải bạn hay người tạo dữ liệu này.");
    }
    if (waiting(entity, row).includes(receiver)) {
      refuse(422, "PT422", "Người này đã nằm trong số người đang phải xử lý.");
    }
    log().handed.push({ table: entity.name, row: id, since: row.state_at, giver: mine.person, receiver, ended: false });
    record(entity, row, { action: null, title: `Chuyển cho ${nameOf(receiver)} xử lý`, note, on_behalf: mine.person === me.id ? null : mine.person });
    tell([receiver], `${entity.nameOf(row)} được chuyển cho bạn xử lý`, `${entity.title} của ${row.owner_name} đang ở trạng thái ${entity.flow.state(row[STATE]).title}.`, entity, row);
  }

  function turnsOf(entity, row) {
    const mine = moves(entity, row).filter(({ fits }) => fits);
    const order = (item) => entity.flow.actions.indexOf(item.action);
    const votes = entity.flow.actions.filter((action) => action.votes && action.by.length > 0 && action.from.includes(row[STATE]));
    return {
      actions: mine.sort((first, second) => order(first) - order(second)).map(({ action, person }) => (person === me.id ? { name: action.name, person: null, person_name: null } : { name: action.name, person, person_name: nameOf(person) })),
      mine: mine.some(({ side }) => !side),
      waiting: namesOf(waiting(entity, row)),
      votes: votes.map((action) => {
        const done = voters(entity, row, action);
        const able = done.length + doers(entity, row).filter((item) => item.action === action).length;
        return { action: action.name, needed: action.votes === EVERYONE ? able : action.votes, able, done: namesOf(done) };
      }),
      may_pass: Boolean(entity.flow.state(row[STATE]).handover) && mine.some(({ side }) => !side),
    };
  }

  const seen = (entity, row) => hats(entity, row).some((hat) => entity.flow.actions.some((action) => mayDo(entity, action, row, hat, me.id))) || log().steps.some((step) => step.table === entity.name && step.row === row.id && step.actor === me.id);
  const waits = (entity, row) => moves(entity, row).some(({ fits, side }) => fits && !side);
  const stepsOf = (entity, id) =>
    log()
      .steps.filter((step) => step.table === entity.name && step.row === id)
      .map((step) => ({ ...step, actor: step.actor && nameOf(step.actor), on_behalf: step.on_behalf && nameOf(step.on_behalf) }));

  return { act, go, pass, entered, turnsOf, seen, waits, stepsOf, waitingFor: (entity, row) => namesOf(waiting(entity, row)).join(", ") };
}
