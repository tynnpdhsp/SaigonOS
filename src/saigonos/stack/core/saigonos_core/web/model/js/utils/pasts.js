// SPDX-License-Identifier: Apache-2.0
import { allHold } from "./conditions.js";
import { STATE } from "./flow.js";

const GAP = 2_700_000;
const REASON = "Chưa phù hợp với kế hoạch của đơn vị.";

// Đường ngắn nhất từ trạng thái đầu tới trạng thái đang có, chỉ đi qua hành động phụ khi không còn cách khác
function wayTo(flow, target, reader) {
  for (const side of [false, true]) {
    const ways = new Map([[flow.first.name, []]]);
    for (const [at, way] of ways) {
      for (const action of flow.actions.filter((item) => item.from.includes(at) && item.by.length > 0 && (side || !item.side))) {
        if (!ways.has(action.to) && allHold(action.when, reader)) {
          ways.set(action.to, [...way, action]);
        }
      }
    }
    if (ways.has(target)) {
      return ways.get(target);
    }
  }
  return [];
}

function doersOf(action, row, crowd) {
  const found = action.by.flatMap((doer) => {
    if (doer.own) {
      return [row.owner];
    }
    if (doer.person) {
      return [row[doer.person] ?? []].flat();
    }
    return crowd.filter((person) => person.id !== row.owner && person.roles.some((role) => doer.roles.includes(role)) && (!doer.unit || person.unit === row.owner_unit)).map(({ id }) => id);
  });
  return [...new Set(found)];
}

// Quá trình xử lý của dữ liệu mẫu, để xem thử thấy đủ ai đã bấm nút nào
export function pastOf(entity, row, crowd, reader) {
  const { flow } = entity;
  const steps = [];
  let at = Date.parse(row.created_at);
  let state = flow.first;
  for (const action of wayTo(flow, row[STATE], reader)) {
    const able = doersOf(action, row, crowd);
    const signed = action.fields.map((name) => row[name]).find((value) => able.includes(value));
    const count = Math.max(1, action.votes === "all" ? able.length : Math.min(action.votes ?? 1, able.length));
    const since = steps.at(-1)?.at ?? row.created_at;
    const next = flow.state(action.to);
    for (let place = 0; place < count; place += 1) {
      at = Math.min(at + GAP, Date.now());
      const moved = place === count - 1;
      steps.push({
        table: entity.name,
        row: row.id,
        since,
        from_title: state.title,
        action: action.name,
        title: action.title,
        to_state: moved ? next.name : null,
        to_title: moved ? next.title : null,
        actor: signed ?? able[(row.id + place) % able.length] ?? null,
        on_behalf: null,
        note: action.note === "required" ? REASON : null,
        at: new Date(at).toISOString(),
      });
    }
    state = next;
  }
  return steps;
}
