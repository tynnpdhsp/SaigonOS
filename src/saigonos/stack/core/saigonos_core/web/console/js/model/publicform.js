// SPDX-License-Identifier: Apache-2.0
import { inner } from "../../../shared/js/utils/names.js";
import { FLOWING } from "./screens.js";
import { isComputed, stateField, typeOf } from "./types.js";

const LISTED = new Set(["reference", "person"]);
const NOT_SHOWN = new Set(["file", ...LISTED]);

export const SENDS = 10;
export const MOST_SENDS = 1000;

const byState = (field) => (field.show_when ?? []).some((condition) => [condition.field, condition.other].includes("state"));
const sendable = (field) => field.title && !isComputed(field) && !LISTED.has(typeOf(field)) && !field.editors?.length && !byState(field);
const showable = (field) => field.title && !NOT_SHOWN.has(typeOf(field)) && !field.viewers?.length;

// Trường cán bộ điền khi xử lý thì lúc mở biểu mẫu chưa được chọn sẵn
const INTERNAL = /nội bộ|ghi chú|xử lý|trả lời|kết quả|kết luận|duyệt/iu;

function firstFields(entity) {
  const asked = new Set((entity.workflow?.actions ?? []).flatMap((action) => [...(action.fields ?? []), ...(action.optional ?? [])]));
  return entity.fields.filter((field) => sendable(field) && (field.required || (!asked.has(field.name) && !INTERNAL.test(field.title)))).map((field) => field.name);
}

const chosenIn = (fields, names) => fields.filter((field) => names.includes(field.name)).map((field) => field.name);

// Trường đã chọn mà nay không dùng được vẫn nằm trong danh sách để người soạn bỏ chọn
export const askable = ({ fields, public: form }) => fields.filter((field) => sendable(field) || form?.fields.includes(field.name));

export function answerable(entity) {
  const chosen = entity.public?.results ?? [];
  const flow = entity.workflow ? [stateField(entity), ...FLOWING] : [];
  return [...flow, ...entity.fields.filter((field) => showable(field) || chosen.includes(field.name))];
}

export function openForm(entity) {
  const codes = entity.fields.filter((field) => typeOf(field) === "code" && showable(field)).map((field) => field.name);
  const results = [...codes, ...(entity.workflow ? ["state"] : [])];
  entity.public = { title: `Gửi ${inner(entity.title)}`, fields: firstFields(entity), ...(results.length > 0 ? { results } : {}) };
}

export function tidyForm(form) {
  for (const key of ["intro", "thanks"]) {
    if (!form[key]?.trim()) {
      delete form[key];
    }
  }
  if (form.results?.length === 0) {
    delete form.results;
  }
  if (form.limit === SENDS || form.limit === undefined) {
    delete form.limit;
  }
}

// Các trường trên biểu mẫu xếp theo thứ tự của bảng
export function chooseField(entity, part, name, checked) {
  const form = entity.public;
  const names = checked ? [...(form[part] ?? []), name] : (form[part] ?? []).filter((item) => item !== name);
  form[part] = chosenIn(part === "fields" ? askable(entity) : answerable(entity), names);
  tidyForm(form);
}

export const pathOf = (manifest, entity) => `/apps/${manifest.name}/gui/${entity.name}`;
