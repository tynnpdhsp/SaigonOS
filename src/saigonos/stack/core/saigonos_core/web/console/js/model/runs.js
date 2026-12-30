// SPDX-License-Identifier: Apache-2.0
import { explained } from "../../../shared/js/utils/errors.js";
import { inner } from "../../../shared/js/utils/names.js";

const GONE = "Tự động hóa này không còn trong bản đang dùng.";
const NO_FUNCTION = "42883";
const SHORT = 26;

export const fits = (text) => (text.length > SHORT ? "wrap" : "nowrap");

export const remains = (entities, { table, automation }) => entities.some((entity) => entity.name === table && entity.automations?.some((item) => item.name === automation));

export function reasonOf(entities, { table, automation, code, error }) {
  const all = entities.map((entity) => ({ rules: [], ...entity, field: (name) => entity.fields.find((field) => field.name === name) }));
  const entity = all.find((item) => item.name === table);
  if (code === NO_FUNCTION && !remains(entities, { table, automation })) {
    return GONE;
  }
  const data = { code, message: error };
  const { field, text } = explained({ data, message: error }, { entities: all }, entity);
  return field ? `${field.title}: ${inner(text)}` : text;
}
