// SPDX-License-Identifier: Apache-2.0
const [, area, app] = location.pathname.split("/");

export const CLIENT = area === "apps" ? app : area;
export const BASE = area === "apps" ? `/apps/${app}/` : `/${area}/`;
