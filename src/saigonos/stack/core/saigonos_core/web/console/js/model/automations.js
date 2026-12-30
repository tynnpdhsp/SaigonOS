// SPDX-License-Identifier: Apache-2.0
import { freeName } from "../../../shared/js/utils/names.js";
import { doerChoices, doerFrom, valueOfDoer } from "./flows.js";
import { isComputed, typeOf } from "./types.js";

const NAME = { length: 26, fallback: "viec" };
const PLACE = /\{([a-z_][a-z0-9_]*(?:\.[a-z_][a-z0-9_]*)?)\}/g;
const SHOWN_PLACE = /\[([^\]]+)\]/g;

export const AUTOMATION_LIMIT = 20;
export const DOING_LIMIT = 10;
export const EVENTS = [
  { event: "create", title: "Khi thêm dòng" },
  { event: "change", title: "Khi một trường đổi" },
  { event: "state", title: "Khi tới một trạng thái", flow: true },
  { event: "late", title: "Khi quá hạn xử lý", flow: true },
  { event: "day", title: "Trước hoặc sau một ngày" },
  { event: "schedule", title: "Theo lịch" },
];
export const DOINGS = [
  { kind: "notify", title: "Gửi thông báo", about: "Trên trang, Telegram và email" },
  { kind: "set", title: "Đổi giá trị trường", about: "Ở dòng này hoặc dòng đang liên kết" },
  { kind: "add", title: "Thêm dòng vào một bảng", about: "Ví dụ ghi nhật ký, tạo phiếu mới" },
  { kind: "act", title: "Chuyển trạng thái", about: "Thực hiện một hành động của quy trình", flow: true },
];
export const WEEK = ["thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật"];
export const CYCLES = [
  { value: "day", title: "Mỗi ngày" },
  { value: "week", title: "Mỗi tuần" },
  { value: "month", title: "Mỗi tháng" },
];

const find = (manifest, name) => manifest.entities.find((entity) => entity.name === name);
export const momentFields = (entity) => entity.fields.filter((field) => field.title && ["date", "datetime"].includes(typeOf(field)));
export const linkFields = (entity) => entity.fields.filter((field) => field.title && field.entity);
export const settable = (entity) => entity.fields.filter((field) => field.title && !isComputed(field) && field.type !== "file");
export const tablesToFill = (manifest) => manifest.entities.filter((entity) => !entity.part_of && entity.title);

export function firstMoment(entity, event) {
  switch (event) {
    case "state":
      return { event, states: [entity.workflow.states.at(-1).name] };
    case "late":
      return { event, states: entity.workflow.states.filter((state) => state.deadline).slice(0, 1).map((state) => state.name) };
    case "day":
      return { event, field: momentFields(entity)[0]?.name ?? "", days: -1, at: "08:00" };
    case "schedule":
      return { event, every: "day", at: "08:00" };
    default:
      return { event };
  }
}

export function firstDoing(manifest, entity, kind) {
  if (kind === "notify") {
    const [role] = manifest.roles;
    return { kind, to: [{ roles: [role.name] }], title: "" };
  }
  if (kind === "set") {
    return { kind, values: [{ field: settable(entity)[0]?.name ?? "", clear: true }] };
  }
  if (kind === "add") {
    const target = tablesToFill(manifest).find((item) => item !== entity) ?? entity;
    return { kind, table: target.name, values: startValues(manifest, entity, target) };
  }
  return { kind, action: entity.workflow?.actions[0]?.name ?? "" };
}

// Điền sẵn các trường bắt buộc và trường liên kết về bảng này
export function startValues(manifest, entity, target) {
  return settable(target)
    .filter((field) => field.entity === entity.name || (field.required && field.default === undefined && !field.show_when?.length))
    .map((field) => (field.entity === entity.name ? { field: field.name, row: true } : { field: field.name, ...firstGiven(manifest, entity, field) }));
}

export function firstGiven(manifest, entity, field) {
  const type = typeOf(field);
  const alike = entity.fields.find((item) => typeOf(item) === type && item.entity === field.entity && item.title);
  if (type === "reference" || type === "person") {
    return field.entity === entity.name ? { row: true } : type === "person" ? { copy: "owner" } : alike ? { copy: alike.name } : { copy: "" };
  }
  if (type === "choice") {
    return { value: field.choices[0]?.value ?? "" };
  }
  if (type === "multi_choice") {
    return alike ? { copy: alike.name } : { clear: true };
  }
  return { value: { boolean: true, date: "today", datetime: "now", integer: 0, number: 0, time: "08:00" }[type] ?? "" };
}

const namesOf = (items, except) => items.filter((item) => item !== except).map((item) => item.name);

export function addAutomation(manifest, entity, live, event = "create") {
  const taken = [...namesOf(entity.automations ?? []), ...namesOf(live?.automations ?? [])];
  const item = { name: freeName("", { ...NAME, taken }), title: "", on: firstMoment(entity, event), do: [firstDoing(manifest, entity, "notify")] };
  entity.automations = [...(entity.automations ?? []), item];
  return item;
}

export function retitleAutomation(entity, live, item, title) {
  item.title = title;
  if (!live?.automations?.some((other) => other.name === item.name)) {
    item.name = freeName(title, { ...NAME, taken: [...namesOf(entity.automations, item), ...namesOf(live?.automations ?? [])] });
  }
}

export function dropAutomation(entity, item) {
  entity.automations = entity.automations.filter((other) => other !== item);
  if (entity.automations.length === 0) {
    delete entity.automations;
  }
}

export const receiverChoices = (manifest, entity, { rowless = false } = {}) => [
  ...doerChoices(manifest, entity).filter((choice) => !rowless || choice.value.startsWith("role:")),
  ...(rowless ? [] : entity.fields.filter((field) => field.title && field.format === "email").map((field) => ({ value: `email:${field.name}`, title: `Email ở ${field.title}` }))),
];

export const valueOfReceiver = (item) => (item.email ? `email:${item.email}` : valueOfDoer(item));
export const receiverFrom = (value) => (value.startsWith("email:") ? { email: value.slice(6) } : doerFrom(value));

export const shownText = (text, operands) => (text ?? "").replace(PLACE, (whole, name) => (operands.find((item) => item.name === name) ? `[${operands.find((item) => item.name === name).title}]` : whole));

export function storedText(text, operands) {
  const plain = (title) => title.trim().toLowerCase();
  return text.replace(SHOWN_PLACE, (whole, title) => {
    const found = operands.find((item) => plain(item.title) === plain(title));
    return found ? `{${found.name}}` : whole;
  });
}

export const mapPlaces = (text, change) => text.replace(PLACE, (_, name) => `{${change(name)}}`);

function momentText(entity, { event, fields = [], states = [], field, days = 0, at = "08:00", every, on_day: day }) {
  const titles = (names) => names.map((name) => entity.fields.find((item) => item.name === name)?.title ?? name).join(", ");
  const steps = states.map((name) => entity.workflow?.states.find((state) => state.name === name)?.title ?? name).join(", ");
  switch (event) {
    case "create":
      return "Khi thêm dòng";
    case "change":
      return fields.length > 0 ? `Khi ${titles(fields)} đổi` : "Khi dòng được sửa";
    case "state":
      return `Khi tới trạng thái ${steps || "chưa chọn"}`;
    case "late":
      return `Khi quá hạn ở ${steps || "trạng thái chưa chọn"}`;
    case "day": {
      const when = days === 0 ? "Đúng" : `${days < 0 ? "Trước" : "Sau"} ${Math.abs(days)} ngày so với`;
      return `${when} ${titles([field])}, lúc ${at}`;
    }
    default: {
      const turn = { day: "Mỗi ngày", week: `Mỗi ${WEEK[(day ?? 1) - 1]}`, month: day === 31 ? "Ngày cuối mỗi tháng" : `Ngày ${day} mỗi tháng` }[every];
      return `${turn} lúc ${at}`;
    }
  }
}

export function sentence(manifest, entity, item) {
  const done = item.do.map((doing) => {
    switch (doing.kind) {
      case "notify": {
        const choices = receiverChoices(manifest, entity);
        const names = (doing.to ?? []).map((to) => choices.find((choice) => choice.value === valueOfReceiver(to))?.title ?? "chưa chọn");
        return `gửi thông báo tới ${[...names, ...(doing.group ? ["nhóm Telegram"] : [])].join(", ") || "chưa chọn ai"}`;
      }
      case "set": {
        const target = doing.link ? find(manifest, entity.fields.find((field) => field.name === doing.link)?.entity) : entity;
        const names = doing.values.map(({ field }) => target?.fields.find((other) => other.name === field)?.title ?? field);
        return `đổi ${names.join(", ")}${doing.link ? ` của ${target?.title}` : ""}`;
      }
      case "add":
        return `thêm dòng vào bảng ${find(manifest, doing.table)?.title ?? "chưa chọn"}`;
      default:
        return `chọn ${entity.workflow?.actions.find((action) => action.name === doing.action)?.title ?? "hành động chưa chọn"}`;
    }
  });
  return `${momentText(entity, item.on)}: ${done.join(", rồi ")}.`;
}

export function forgetField(manifest, target, name) {
  for (const entity of manifest.entities) {
    for (const item of entity.automations ?? []) {
      if (entity === target) {
        item.on.fields &&= item.on.fields.filter((other) => other !== name);
        if (item.on.field === name) {
          item.on.field = "";
        }
      }
      for (const doing of item.do) {
        const into = doing.kind === "add" ? find(manifest, doing.table) : doing.link ? find(manifest, entity.fields.find((field) => field.name === doing.link)?.entity) : entity;
        if (into === target) {
          doing.values &&= doing.values.filter((given) => given.field !== name);
        }
        if (entity === target) {
          doing.to &&= doing.to.filter((to) => to.person !== name && to.email !== name);
        }
      }
    }
  }
}
