// SPDX-License-Identifier: Apache-2.0
import { keepScreen, screensOf } from "./rows.js";

let kept = null;

const placeOf = (entity, screen) => [entity.name, screen.name].filter(Boolean).join(".");

export async function settingsOf(entity, screen) {
  kept ??= await screensOf().catch(() => ({}));
  const { columns = [], sort = [], ...rest } = kept[placeOf(entity, screen)] ?? {};
  // Trường đã chọn có thể đã bị bỏ, hoặc người dùng không còn được xem
  const known = (name) => Boolean(entity.shown(name.replace(/^-/, "")));
  return { ...rest, columns: columns.filter(known), sort: sort.filter(known) };
}

export async function keepSettings(entity, screen, changes) {
  const place = placeOf(entity, screen);
  const fresh = Object.entries({ ...kept?.[place], ...changes }).filter(([, value]) => value?.length > 0);
  await keepScreen(place, Object.fromEntries(fresh));
  kept = { ...kept, [place]: Object.fromEntries(fresh) };
}
