// SPDX-License-Identifier: Apache-2.0
import { call } from "../../../shared/js/services/api.js";

const REALM = "/auth/admin/realms/saigonos";

const usersPath = (query) => `${REALM}/users${query ? `?${new URLSearchParams(query)}` : ""}`;
const rolesPath = (id) => `${REALM}/users/${encodeURIComponent(id)}/role-mappings/realm`;

export function users(search, first, max, signal) {
  return call(usersPath({ briefRepresentation: "true", search, first, max }), { signal });
}

export function countUsers(search, signal) {
  return call(`${REALM}/users/count?${new URLSearchParams({ search })}`, { signal });
}

export function userOf(id, signal) {
  return call(`${REALM}/users/${encodeURIComponent(id)}`, { signal });
}

export function rolesOf(id, signal) {
  return call(rolesPath(id), { signal });
}

export function roleOf(name) {
  return call(`${REALM}/roles/${encodeURIComponent(name)}`);
}

export function holdersOf(role, max, signal) {
  return call(`${REALM}/roles/${encodeURIComponent(role)}/users?${new URLSearchParams({ first: 0, max, briefRepresentation: "true" })}`, { signal });
}

const brief = ({ id, name }) => ({ id, name });

export async function changeRoles(id, added, removed) {
  if (added.length > 0) {
    await call(rolesPath(id), { method: "POST", json: added.map(brief) });
  }
  if (removed.length > 0) {
    await call(rolesPath(id), { method: "DELETE", json: removed.map(brief) });
  }
}
