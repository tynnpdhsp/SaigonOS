// SPDX-License-Identifier: Apache-2.0
import { keepScreen, screensOf } from "./rows.js";

let kept = null;

const placeOf = (entity, screen) => [entity.name, screen.name].filter(Boolean).join(".");

export async function settingsOf(entity, screen) {
  kept ??= await screensOf().catch(() => ({}));
  return kept[placeOf(entity, screen)] ?? {};
}

export async function keepSettings(entity, screen, changes) {
  const place = placeOf(entity, screen);
  const fresh = Object.entries({ ...kept?.[place], ...changes }).filter(([, value]) => value?.length > 0);
  await keepScreen(place, Object.fromEntries(fresh));
  kept = { ...kept, [place]: Object.fromEntries(fresh) };
}
