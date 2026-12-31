// SPDX-License-Identifier: Apache-2.0
export const MOST_FILES = 5;

export const attached = (entity, values) => entity.fields.filter((field) => field.type === "file").flatMap((field) => values[field.name] ?? []);
