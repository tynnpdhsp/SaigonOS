// SPDX-License-Identifier: Apache-2.0
import { freeName, inner } from "../../../shared/js/utils/names.js";
import { mapStates } from "./places.js";
import { typeOf } from "./types.js";

const STATE = { length: 26, fallback: "trang_thai" };
const ACTION = { length: 26, fallback: "hanh_dong" };
const HANDLER = "Người xử lý";
const FROM_LISTS = ["fields", "optional", "when"];
const REASON = { note: "required" };

export const STATE_LIMIT = 20;
export const ACTION_LIMIT = 40;
export const UNITS = [
  { value: "workdays", title: "ngày làm việc" },
  { value: "days", title: "ngày" },
  { value: "hours", title: "giờ" },
];
export const NOTES = [
  { value: "optional", title: "Ghi ý kiến nếu muốn" },
  { value: "required", title: "Bắt buộc ghi ý kiến" },
  { value: "none", title: "Không hỏi ý kiến" },
];
export const STYLES = [
  { value: "primary", title: "Nút chính" },
  { value: "secondary", title: "Nút thường" },
  { value: "danger", title: "Nút đỏ" },
];

export const stateOf = (flow, name) => flow.states.find((state) => state.name === name);
export const personFields = (entity) => entity.fields.filter((field) => typeOf(field) === "person" && field.title);
export const isNumber = (field) => ["integer", "number", "formula", "rollup"].includes(typeOf(field));

export function valueOfDoer(doer) {
  if (doer.own) {
    return "own";
  }
  return typeof doer.person === "string" ? `person:${doer.person}` : `${doer.unit ? "unit" : "role"}:${doer.roles?.[0] ?? ""}`;
}

export function doerFrom(value) {
  const [kind, name] = [value.slice(0, value.indexOf(":")), value.slice(value.indexOf(":") + 1)];
  if (value === "own") {
    return { own: true };
  }
  return kind === "person" ? { person: name } : { roles: [name], ...(kind === "unit" ? { unit: true } : {}) };
}

export function doerChoices(manifest, entity, { own = true } = {}) {
  const roles = manifest.roles.filter((role) => role.description);
  return [
    ...(own ? [{ value: "own", title: "Người tạo" }] : []),
    ...roles.map((role) => ({ value: `role:${role.name}`, title: role.description })),
    ...roles.map((role) => ({ value: `unit:${role.name}`, title: `${role.description} cùng đơn vị với người tạo` })),
    ...personFields(entity).map((field) => ({ value: `person:${field.name}`, title: `Người ghi ở ${field.title}` })),
  ];
}

export function doerText(manifest, entity, action) {
  const choices = doerChoices(manifest, entity);
  const names = action.by.map((doer) => choices.find((choice) => choice.value === valueOfDoer(doer))?.title ?? "vai trò chưa chọn");
  return names.length > 0 ? names.join(", hoặc ") : "Hệ thống";
}

function shortName(manifest, doer) {
  const role = doer.roles && manifest.roles.find((item) => item.name === doer.roles[0]);
  return role ? inner(role.description) : "người duyệt";
}

const cancelled = [
  { name: "huy", title: "Hủy", from: ["soan"], to: "da_huy", by: [{ own: true }], side: true, note: "none", style: "danger" },
  { name: "mo_lai", title: "Mở lại", from: ["da_huy"], to: "soan", by: [{ own: true }], side: true, note: "none" },
];
const drafting = { name: "soan", title: "Đang soạn", editable: true };
const sending = (to) => ({ name: "gui", title: "Gửi duyệt", from: ["soan"], to, by: [{ own: true }], note: "none" });
const recalling = (from) => ({ name: "thu_hoi", title: "Thu hồi", from: [from], to: "soan", by: [{ own: true }], side: true, note: "none" });
const ENDS = [
  { name: "dong_y", title: "Đồng ý", color: "green" },
  { name: "tu_choi", title: "Từ chối", color: "red" },
  { name: "da_huy", title: "Đã hủy" },
];

function oneLevel(manifest, { first }) {
  const by = [first];
  return {
    states: [drafting, { name: "cho_duyet", title: "Chờ duyệt", color: "gold", handover: true }, ...ENDS],
    actions: [
      sending("cho_duyet"),
      { name: "duyet", title: "Duyệt", from: ["cho_duyet"], to: "dong_y", by },
      { name: "tu_choi", title: "Từ chối", from: ["cho_duyet"], to: "tu_choi", by, ...REASON, style: "danger" },
      { name: "tra_lai", title: "Trả lại", from: ["cho_duyet"], to: "soan", by, ...REASON, side: true },
      recalling("cho_duyet"),
      ...cancelled,
    ],
  };
}

function twoLevels(manifest, { first, second, limit }) {
  const [one, two] = [first, second].map((doer) => shortName(manifest, doer));
  const steps = limit
    ? [
        { name: "duyet", title: "Duyệt", from: ["cho_cap_1"], to: "dong_y", by: [first], when: [{ field: limit.field, op: "<=", value: limit.value }] },
        { name: "trinh", title: "Duyệt và trình cấp trên", from: ["cho_cap_1"], to: "cho_cap_2", by: [first], when: [{ field: limit.field, op: ">", value: limit.value }] },
      ]
    : [{ name: "duyet", title: "Duyệt", from: ["cho_cap_1"], to: "cho_cap_2", by: [first] }];
  return {
    states: [
      drafting,
      { name: "cho_cap_1", title: one === two ? "Chờ duyệt lần 1" : `Chờ ${one} duyệt`, color: "gold", handover: true },
      { name: "cho_cap_2", title: one === two ? "Chờ duyệt lần 2" : `Chờ ${two} duyệt`, color: "gold", handover: true },
      ...ENDS,
    ],
    actions: [
      sending("cho_cap_1"),
      ...steps,
      { name: "duyet_lan_2", title: "Duyệt", from: ["cho_cap_2"], to: "dong_y", by: [second] },
      { name: "tu_choi", title: "Từ chối", from: ["cho_cap_1"], to: "tu_choi", by: [first], ...REASON, style: "danger" },
      { name: "tu_choi_lan_2", title: "Từ chối", from: ["cho_cap_2"], to: "tu_choi", by: [second], ...REASON, style: "danger" },
      { name: "tra_lai", title: "Trả lại", from: ["cho_cap_1"], to: "soan", by: [first], ...REASON, side: true },
      { name: "tra_lai_lan_2", title: "Trả lại", from: ["cho_cap_2"], to: "soan", by: [second], ...REASON, side: true },
      recalling("cho_cap_1"),
      ...cancelled,
    ],
  };
}

function handling(manifest, { first }, entity) {
  let field = personFields(entity).find((item) => item.title === HANDLER);
  if (!field) {
    field = { name: freeName(HANDLER, { length: 26, fallback: "truong", taken: entity.fields.map((item) => item.name) }), title: HANDLER, type: "person", ...(first.roles ? { editors: [...first.roles] } : {}) };
    entity.fields.push(field);
  }
  const by = [first];
  const handler = [{ person: field.name }];
  return {
    states: [
      { name: "moi_gui", title: "Mới gửi", color: "blue" },
      { name: "dang_xu_ly", title: "Đang xử lý", color: "gold", handover: true, deadline: { after: 3, unit: "workdays", remind: 8 } },
      { name: "da_xong", title: "Đã xong", color: "green" },
      { name: "khong_nhan", title: "Không tiếp nhận", color: "red" },
    ],
    actions: [
      { name: "phan_cong", title: "Tiếp nhận và phân công", from: ["moi_gui"], to: "dang_xu_ly", by, fields: [field.name] },
      { name: "khong_nhan", title: "Không tiếp nhận", from: ["moi_gui"], to: "khong_nhan", by, ...REASON, style: "danger" },
      { name: "hoan_thanh", title: "Báo đã xong", from: ["dang_xu_ly"], to: "da_xong", by: handler, ...REASON },
      { name: "phan_cong_lai", title: "Phân công lại", from: ["dang_xu_ly"], to: "dang_xu_ly", by, fields: [field.name], side: true },
      { name: "mo_lai", title: "Yêu cầu xử lý lại", from: ["da_xong"], to: "dang_xu_ly", by: [{ own: true }], ...REASON, side: true },
    ],
  };
}

const blank = () => ({
  states: [drafting, { name: "da_xong", title: "Đã xong", color: "green" }],
  actions: [{ name: "hoan_thanh", title: "Hoàn thành", from: ["soan"], to: "da_xong", by: [{ own: true }] }],
});

export const STARTS = [
  { kind: "one", title: "Duyệt một cấp", about: "Người tạo gửi, một người duyệt, từ chối hoặc trả lại. Ví dụ: đơn nghỉ phép.", asks: ["first"], make: oneLevel },
  { kind: "two", title: "Duyệt hai cấp", about: "Cấp hai có thể chỉ cần khi vượt một mức. Ví dụ: đề nghị trên 5 triệu đồng.", asks: ["first", "second", "limit"], make: twoLevels },
  { kind: "handle", title: "Tiếp nhận và xử lý yêu cầu", about: "Bộ phận tiếp nhận phân công người xử lý, có hạn xử lý. Ví dụ: báo hỏng thiết bị.", asks: ["first"], make: handling },
  { kind: "blank", title: "Tự đặt các bước", about: "Bắt đầu với hai trạng thái rồi thêm dần.", asks: [], make: blank },
];

export function startFlow(manifest, entity, kind, picked, existing = null) {
  const made = STARTS.find((item) => item.kind === kind).make(manifest, picked, entity);
  entity.workflow = structuredClone(made);
  entity.comments = true;
  if (existing) {
    entity.workflow.existing = existing;
  }
}

const namesOf = (items, except) => items.filter((item) => item !== except).map((item) => item.name);
const takenStates = (entity, live, except) => [...namesOf(entity.workflow.states, except), ...entity.workflow.states.flatMap((state) => state.replaces ?? []), ...(live?.states ?? []).map((state) => state.name)];

export function addState(entity, live, title = "") {
  const state = { name: freeName(title, { ...STATE, taken: takenStates(entity, live) }), title };
  entity.workflow.states.push(state);
  return state;
}

export function retitleState(manifest, entity, live, state, title) {
  state.title = title;
  if (live?.states.some((item) => item.name === state.name)) {
    return;
  }
  const old = state.name;
  state.name = freeName(title, { ...STATE, taken: takenStates(entity, live, state).filter((name) => name !== old) });
  mapStates(manifest, entity, old, state.name);
}

export function dropState(entity, state) {
  const flow = entity.workflow;
  flow.states = flow.states.filter((item) => item !== state);
  flow.actions = flow.actions.filter((action) => action.to !== state.name);
  flow.actions.forEach((action) => (action.from = action.from.filter((name) => name !== state.name)));
  flow.actions = flow.actions.filter((action) => action.from.length > 0);
  if (flow.existing === state.name) {
    delete flow.existing;
  }
  (entity.automations ?? []).filter((item) => item.on.states).forEach((item) => (item.on.states = item.on.states.filter((name) => name !== state.name)));
  entity.fields.filter((field) => field.at === state.name).forEach((field) => delete field.at);
}

export function addAction(entity, live, title = "") {
  const { states, actions } = entity.workflow;
  const taken = [...namesOf(actions), ...namesOf(live?.actions ?? [])];
  const action = { name: freeName(title, { ...ACTION, taken }), title, from: [states[0].name], to: states.at(-1).name, by: [{ own: true }] };
  actions.push(action);
  return action;
}

export function retitleAction(entity, live, action, title) {
  action.title = title;
  if (live?.actions.some((item) => item.name === action.name)) {
    return;
  }
  const old = action.name;
  action.name = freeName(title, { ...ACTION, taken: [...namesOf(entity.workflow.actions, action), ...namesOf(live?.actions ?? [])] });
  entity.workflow.states.filter((state) => state.deadline?.then === old).forEach((state) => (state.deadline.then = action.name));
  (entity.automations ?? []).flatMap((item) => item.do).filter((doing) => doing.action === old).forEach((doing) => (doing.action = action.name));
}

export function dropAction(entity, action) {
  entity.workflow.actions = entity.workflow.actions.filter((item) => item !== action);
  entity.workflow.states.filter((state) => state.deadline?.then === action.name).forEach((state) => delete state.deadline.then);
}

export function tidyAction(action) {
  for (const key of ["side", "owner_too", "votes"]) {
    if (!action[key]) {
      delete action[key];
    }
  }
  FROM_LISTS.filter((key) => action[key]?.length === 0).forEach((key) => delete action[key]);
  if (action.note === "optional") {
    delete action.note;
  }
  if (action.style === (action.side ? "secondary" : "primary")) {
    delete action.style;
  }
}

export function tidyState(state) {
  for (const key of ["editable", "handover"]) {
    if (!state[key]) {
      delete state[key];
    }
  }
  if (state.color === "gray") {
    delete state.color;
  }
  if (state.deadline && state.deadline.after === undefined && state.deadline.field === undefined) {
    delete state.deadline;
  }
}

export function droppedStates(flow, live) {
  const kept = new Set(namesOf(flow.states));
  return (live?.states ?? []).filter((state) => !kept.has(state.name)).map((state) => ({ ...state, moved: flow.states.find((item) => item.replaces?.includes(state.name))?.name ?? "" }));
}

export function replaceState(flow, old, fresh) {
  for (const state of flow.states) {
    const replaces = (state.replaces ?? []).filter((name) => name !== old);
    if (state.name === fresh) {
      replaces.push(old);
    }
    if (replaces.length > 0) {
      state.replaces = replaces;
    } else {
      delete state.replaces;
    }
  }
}

export const deadlineText = (state, entity) => {
  const { after, unit = "workdays", field } = state.deadline ?? {};
  if (field) {
    return `Hạn theo ${entity.fields.find((item) => item.name === field)?.title ?? field}`;
  }
  return after === undefined ? null : `Hạn ${after} ${UNITS.find((item) => item.value === unit).title}`;
};
