// SPDX-License-Identifier: Apache-2.0
import { api, ApiError, call } from "../../../shared/js/services/api.js";

const REALM = "/auth/admin/realms/saigonos";
const TAKEN = "Tên đăng nhập hoặc email này đã có tài khoản khác dùng.";
const WEAK = "Mật khẩu cần ít nhất 8 ký tự, có chữ hoa, chữ thường, chữ số và ký tự đặc biệt.";

const usersPath = (query) => `${REALM}/users${query ? `?${new URLSearchParams(query)}` : ""}`;
const userPath = (id, part = "") => `${REALM}/users/${encodeURIComponent(id)}${part}`;
const rolesPath = (id) => `${REALM}/users/${encodeURIComponent(id)}/role-mappings/realm`;

export function users(search, first, max, signal) {
  return call(usersPath({ briefRepresentation: "false", search, first, max }), { signal });
}

export function countUsers(search, signal) {
  return call(`${REALM}/users/count?${new URLSearchParams({ search })}`, { signal });
}

export function userOf(id, signal) {
  return call(userPath(id), { signal });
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
const synced = () => api("people/sync", { method: "POST" }).catch(() => null);

async function changing(act) {
  try {
    await act();
  } catch (error) {
    if (error instanceof ApiError && error.status === 409) {
      throw new Error(TAKEN);
    }
    if (error instanceof ApiError && error.data?.error?.startsWith("invalidPassword")) {
      throw new Error(WEAK);
    }
    throw error;
  }
  await synced();
}

export async function createUser(person, password) {
  const credentials = [{ type: "password", value: password, temporary: true }];
  await changing(() => call(`${REALM}/users`, { method: "POST", json: { ...person, enabled: true, credentials } }));
  const [made] = await call(usersPath({ username: person.username, exact: "true" }));
  return made.id;
}

export const saveUser = (person) => changing(() => call(userPath(person.id), { method: "PUT", json: person }));

export async function allowUser(person, enabled) {
  await saveUser({ ...person, enabled });
  if (!enabled) {
    await call(userPath(person.id, "/logout"), { method: "POST" });
  }
}

export async function setPassword(id, password, temporary) {
  await changing(() => call(userPath(id, "/reset-password"), { method: "PUT", json: { type: "password", value: password, temporary } }));
}

export async function changeRoles(id, added, removed) {
  if (added.length > 0) {
    await call(rolesPath(id), { method: "POST", json: added.map(brief) });
  }
  if (removed.length > 0) {
    await call(rolesPath(id), { method: "DELETE", json: removed.map(brief) });
  }
  await synced();
}
