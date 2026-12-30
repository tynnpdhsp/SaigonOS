// SPDX-License-Identifier: Apache-2.0
import { api } from "../../../shared/js/services/api.js";

export const PAGE_SIZE = 50;

export const listAutomations = (app, signal) => api(`apps/${app}/automations`, { signal });
export const switchAutomation = (app, item, off) => api(`apps/${app}/automations/${item.table}/${item.name}`, { method: "PUT", json: { off } });
export const retryRuns = (app, run = null) => api(`apps/${app}/automation-runs/retry`, { method: "POST", json: { run } });

export function listRuns(app, wanted, signal) {
  const query = new URLSearchParams(Object.entries(wanted).filter(([, value]) => value));
  return api(`apps/${app}/automation-runs?${query}`, { signal });
}
