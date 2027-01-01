// SPDX-License-Identifier: Apache-2.0
import { api } from "../../../shared/js/services/api.js";

export const listKeys = (signal) => api("keys", { signal });
export const saveRotation = (days) => api("keys/rotation", { method: "PUT", json: { every_days: days } });
export const saveKey = (path, value) => api(`keys/${path}`, { method: "PUT", json: { value } });
export const saveChannel = (name, settings) => api(`keys/${name}`, { method: "PUT", json: settings });
export const testChannel = (name, body = {}) => api(`keys/${name}/test`, { method: "POST", json: body });
export const removeKey = (path) => api(`keys/${path}`, { method: "DELETE" });
export const listHistory = (path) => api(`keys/history/${path}`);
export const reuseKey = (path, version) => api(`keys/reuse/${path}`, { method: "POST", json: { version } });
