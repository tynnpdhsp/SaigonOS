// SPDX-License-Identifier: Apache-2.0
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

globalThis.location = { pathname: "/apps/thiet-bi/", origin: "http://localhost:9080" };

export const WEB = new URL("../../src/saigonos/stack/core/saigonos_core/web/", import.meta.url).href;
export const DESCRIBED = JSON.parse(execFileSync("python3", [fileURLToPath(new URL("described.py", import.meta.url))], { encoding: "utf8" }));
