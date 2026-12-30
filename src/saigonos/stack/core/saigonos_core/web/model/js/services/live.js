// SPDX-License-Identifier: Apache-2.0
import { call } from "../../../shared/js/services/api.js";
import { accessToken, signedIn } from "../../../shared/js/services/auth.js";
import { CLIENT } from "../../../shared/js/utils/site.js";

const ADDRESS = "/realtime/connection/websocket";
const PAUSES = [2_000, 10_000, 30_000, 60_000];

// Centrifugo gửi mỗi dòng một đối tượng JSON, đối tượng trống là ping cần trả lời
export function follow(told) {
  let tries = 0;

  async function open() {
    const channel = `user:${CLIENT}.${signedIn()}`;
    const [token, { token: ticket }] = await Promise.all([accessToken(), call("/core/realtime/token", { method: "POST", json: { channel } })]);
    const socket = new WebSocket(`${location.origin.replace(/^http/, "ws")}${ADDRESS}`);
    const send = (message) => socket.send(JSON.stringify(message));
    socket.onopen = () => {
      send({ id: 1, connect: { token } });
      send({ id: 2, subscribe: { channel, token: ticket } });
    };
    socket.onmessage = ({ data }) => {
      for (const line of String(data).split("\n").filter(Boolean)) {
        const message = JSON.parse(line);
        if (Object.keys(message).length === 0) {
          send({});
        } else if (message.id === 2 && !message.error) {
          tries = 0;
        } else if (message.push?.pub?.data?.notification) {
          told(message.push.pub.data.notification);
        }
      }
    };
    socket.onclose = later;
  }

  function later() {
    setTimeout(start, PAUSES[Math.min(tries, PAUSES.length - 1)]);
    tries += 1;
  }

  const start = () => open().catch(later);
  start();
}
