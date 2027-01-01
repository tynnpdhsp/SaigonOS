// SPDX-License-Identifier: Apache-2.0
export const SECURITY = [
  { value: "", title: "Tự chọn theo cổng" },
  { value: "starttls", title: "STARTTLS, cổng 587" },
  { value: "tls", title: "TLS, cổng 465" },
  { value: "none", title: "Không mã hóa, không đăng nhập" },
];
export const CYCLES = [
  { value: "", title: "Không tự đổi" },
  { value: "30", title: "Tự đổi mỗi 30 ngày" },
  { value: "90", title: "Tự đổi mỗi 90 ngày" },
  { value: "180", title: "Tự đổi mỗi 180 ngày" },
  { value: "365", title: "Tự đổi mỗi năm" },
];
const ACTIONS = {
  set: "Nhập trên console",
  reuse: "Dùng lại bản cũ",
  import: "Chuyển từ file .env",
  rotate: "Tự tạo giá trị mới",
};
const REFUSED = 502;

export const appPath = (service) => `apps/${service.app}/${service.key}`;
export const actionText = (action) => ACTIONS[action] ?? "Không rõ";
export const securityText = (value) => SECURITY.find((item) => item.value === value)?.title ?? value;

export function callText(service) {
  if (!service.last_call_at) {
    return { text: null, ok: null };
  }
  if (service.last_outcome === "completed" && service.last_status < 400) {
    return { text: "Thành công", ok: true };
  }
  if (service.last_status === REFUSED) {
    return { text: "Không gọi được hoặc khóa bị từ chối", ok: false };
  }
  return { text: service.last_status ? `Service trả về mã ${service.last_status}` : "Không có trả lời", ok: false };
}

export function historyRows(versions) {
  return versions.map((item) => ({
    ...item,
    state: item.current ? "Đang dùng" : item.usable ? null : "Đã xóa",
    who: item.changed_name ?? "Hệ thống",
    how: actionText(item.action),
    reusable: item.usable && !item.current,
  }));
}

export const channelState = (channel) =>
  channel.ready ? { text: "Đang bật", kind: "green" } : channel.problem ? { text: "Cấu hình sai", kind: "red" } : { text: "Chưa cấu hình", kind: "gray" };
