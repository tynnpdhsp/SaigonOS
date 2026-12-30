// SPDX-License-Identifier: Apache-2.0
const [, area, app] = location.pathname.split("/");

const PREVIEW = "xem-thu";

export const CLIENT = area === "apps" ? app : area;
export const BASE = area === "apps" || app === PREVIEW ? `/${area}/${app}/` : `/${area}/`;
