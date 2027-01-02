// SPDX-License-Identifier: Apache-2.0
import { sha256 } from "../utils/sha256.js";
import { BASE, CLIENT } from "../utils/site.js";

const ENDPOINT = "/auth/realms/saigonos/protocol/openid-connect";
const REFRESH_MARGIN = 15_000;
const TOKENS = `saigonos.${CLIENT}.tokens`;
const LOGIN = `saigonos.${CLIENT}.login`;

let session = null;
let refreshing = null;

const redirect = () => `${location.origin}${BASE}`;

function base64url(bytes) {
  const text = Array.from(bytes, (byte) => String.fromCharCode(byte)).join("");
  return btoa(text).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

function randomText(length) {
  return base64url(crypto.getRandomValues(new Uint8Array(length)));
}

async function digest(text) {
  const bytes = new TextEncoder().encode(text);
  return crypto.subtle ? new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)) : sha256(bytes);
}

function claimsOf(token) {
  const part = token.split(".")[1].replaceAll("-", "+").replaceAll("_", "/");
  const text = atob(part.padEnd(Math.ceil(part.length / 4) * 4, "="));
  return JSON.parse(new TextDecoder().decode(Uint8Array.from(text, (char) => char.charCodeAt(0))));
}

export async function login() {
  const verifier = randomText(48);
  const state = randomText(16);
  const back = `${location.pathname}${location.search}`;
  sessionStorage.setItem(LOGIN, JSON.stringify({ verifier, state, back }));
  const query = new URLSearchParams({
    client_id: CLIENT,
    redirect_uri: redirect(),
    response_type: "code",
    response_mode: "fragment",
    scope: "openid",
    code_challenge: base64url(await digest(verifier)),
    code_challenge_method: "S256",
    state,
  });
  location.assign(`${ENDPOINT}/auth?${query}`);
  return new Promise(() => {});
}

async function exchange(form) {
  const reply = await fetch(`${ENDPOINT}/token`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ client_id: CLIENT, ...form }),
  });
  if (reply.status >= 500) {
    throw new Error("Hệ thống đang chạy lại. Hãy thử lại sau ít giây.");
  }
  if (!reply.ok) {
    return false;
  }
  const tokens = await reply.json();
  session = {
    token: tokens.access_token,
    refresh: tokens.refresh_token,
    id: tokens.id_token ?? session?.id,
    expires: Date.now() + tokens.expires_in * 1000,
  };
  sessionStorage.setItem(TOKENS, JSON.stringify(session));
  return true;
}

async function finishLogin(params) {
  const saved = JSON.parse(sessionStorage.getItem(LOGIN) ?? "null");
  sessionStorage.removeItem(LOGIN);
  history.replaceState(null, "", saved?.back ?? BASE);
  if (params.has("error")) {
    throw new Error(params.get("error_description") ?? "Đăng nhập không thành công.");
  }
  if (!saved || saved.state !== params.get("state")) {
    return login();
  }
  const form = { grant_type: "authorization_code", redirect_uri: redirect(), code: params.get("code"), code_verifier: saved.verifier };
  return (await exchange(form)) || login();
}

function renew() {
  refreshing ??= exchange({ grant_type: "refresh_token", refresh_token: session.refresh }).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

export async function signIn() {
  const params = new URLSearchParams(location.hash.slice(1));
  if (params.has("state") && (params.has("code") || params.has("error"))) {
    await finishLogin(params);
  } else {
    session = JSON.parse(sessionStorage.getItem(TOKENS) ?? "null");
    if (!session || !(await renew())) {
      sessionStorage.removeItem(TOKENS);
      await login();
    }
  }
  return claimsOf(session.token);
}

export const signedIn = () => claimsOf(session.token).sub;

export async function accessToken() {
  if (Date.now() > session.expires - REFRESH_MARGIN && !(await renew())) {
    sessionStorage.removeItem(TOKENS);
    await login();
  }
  return session.token;
}

export function logout() {
  const query = new URLSearchParams({ client_id: CLIENT, post_logout_redirect_uri: redirect() });
  if (session?.id) {
    query.set("id_token_hint", session.id);
  }
  sessionStorage.removeItem(TOKENS);
  location.assign(`${ENDPOINT}/logout?${query}`);
}
