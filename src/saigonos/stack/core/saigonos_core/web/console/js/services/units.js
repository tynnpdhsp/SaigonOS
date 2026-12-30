// SPDX-License-Identifier: Apache-2.0
import { api } from "../../../shared/js/services/api.js";

export const knownUnits = (signal) => api("units", { signal });
