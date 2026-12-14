<!-- SPDX-License-Identifier: Apache-2.0 -->
# Service bên ngoài

Ứng dụng gọi được service bên ngoài, ví dụ một API AI, mà khóa API không tới trình duyệt. Ứng dụng khai service trong bản khai báo. Quản trị viên đặt khóa trong file `.env`. Service `core` gắn khóa vào lời gọi rồi chuyển lời gọi đi. Lõi không đọc và không sửa nội dung của lời gọi.

## Khai báo service

Ví dụ, để ứng dụng mẫu `phong-may` gọi một service AI, bản khai báo có thêm mục sau:

```json
"services": [
  {
    "name": "ai",
    "url": "https://ai.example.com/api/v1",
    "key": "PHONG_MAY_AI_KEY",
    "header": "Authorization",
    "prefix": "Bearer ",
    "calls": [
      { "method": "POST", "path": "/chat/completions" },
      { "method": "GET", "path": "/models/**" }
    ],
    "limit": 20
  }
]
```

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `name` | Có | Tên service, viết theo quy tắc của tên ứng dụng |
| `url` | Có | Địa chỉ gốc của service, bắt đầu bằng `https://` hoặc `http://`, có thể kèm đường dẫn |
| `key` | Có | Tên biến chứa khóa trong file `.env` |
| `header` | Có | Header mang khóa, ví dụ `Authorization` hoặc `X-Api-Key` |
| `prefix` | Không | Phần đặt trước khóa trong header, ví dụ `Bearer `. Mặc định để trống |
| `calls` | Có | Các lời gọi được chuyển tới service, tối đa 20 lời gọi. Mỗi lời gọi gồm phương thức `method` và đường dẫn `path` |
| `limit` | Không | Số lời gọi tối đa mỗi phút của một người dùng, từ 1 đến 600. Mặc định là 20 |

Phần khai báo tuân theo các quy tắc sau:

- Mỗi ứng dụng khai tối đa 10 service. Tên service không được khai báo hai lần.
- Đường dẫn của lời gọi tính từ `url` và viết theo cú pháp glob. Dấu `*` khớp với một cấp, dấu `**` khớp với nhiều cấp.
- Tên máy trong `url` là tên miền đầy đủ hoặc địa chỉ IP. Lõi không nhận `localhost`, tên service của lõi như `etcd`, địa chỉ loopback, link-local, multicast và địa chỉ dành riêng.
- `url` không chứa tên đăng nhập, mật khẩu, query hay fragment.
- Địa chỉ bắt đầu bằng `http://` vẫn hợp lệ, nhưng lệnh kiểm tra in cảnh báo vì khóa được gửi đi mà không được mã hóa. Chỉ nên dùng `http://` trong mạng nội bộ tin cậy.
- Header mang khóa không được là header mà service `core` tự đặt: `Accept-Encoding`, `Connection`, `Content-Length`, `Content-Type`, `Cookie`, `Host`, `Keep-Alive`, `Proxy-Authorization`, `Proxy-Connection`, `TE`, `Trailer`, `Transfer-Encoding` và `Upgrade`.
- Tên khóa gồm chữ hoa không dấu, chữ số và dấu gạch dưới. Tên bắt đầu bằng tên ứng dụng viết hoa, dấu gạch ngang đổi thành dấu gạch dưới, rồi tới một dấu gạch dưới. Ví dụ, ứng dụng `phong-may` dùng tên `PHONG_MAY_AI_KEY`.
- Tên khóa không bắt đầu bằng nhóm biến của lõi: `APISIX_`, `CADDY_`, `CENTRIFUGO_`, `COMPOSE_`, `CORE_`, `GRAFANA_`, `KEYCLOAK_`, `OPERATON_`, `POSTGREST_`, `POSTGRES_`, `SAIGONOS_`, `SEAWEEDFS_`, `SMTP_` và `TELEGRAM_`.

## Đặt khóa

Quản trị viên thêm khóa vào file `.env` của thư mục làm việc rồi chạy `saigonos up`. Ví dụ:

```
PHONG_MAY_AI_KEY=khoa-do-dich-vu-cap
```

Lệnh `saigonos up` đọc bản khai báo của các ứng dụng trong thư mục `apps`, rồi ghi các khóa đã khai vào file `app-keys.env` của thư mục làm việc. Service `core` chỉ nhận các khóa trong file này, không nhận các mật khẩu khác của file `.env`. File `app-keys.env` do lệnh `saigonos init` và `saigonos up` tạo ra và chỉ tài khoản cài đặt đọc được. Không sửa tay file này. Để đổi hoặc gỡ khóa, sửa file `.env` rồi chạy lại `saigonos up`.

Khi chưa có khóa, service ở trạng thái tắt và ứng dụng vẫn chạy. Lệnh `saigonos doctor` ghi trạng thái của từng service, ví dụ:

```text
BÌNH THƯỜNG    Service phong-may/ai    đang tắt vì file .env chưa có khóa PHONG_MAY_AI_KEY
```

Khi file `.env` đã có khóa nhưng service `core` chưa nhận khóa, dòng này báo lỗi và nhắc chạy `saigonos up`.

## Gọi service

Ứng dụng gọi service qua địa chỉ `/core/ext/<tên ứng dụng>/<tên service>/<đường dẫn>`, kèm access token của người dùng. Đường dẫn và query string được nối vào `url` của service. Ví dụ, lời gọi sau được chuyển tới `https://ai.example.com/api/v1/chat/completions`, rồi hiện từng phần của câu trả lời ngay khi nhận được:

```js
const reply = await fetch("/core/ext/phong-may/ai/chat/completions", {
  method: "POST",
  headers: {
    Authorization: `Bearer ${accessToken}`,
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  },
  body: JSON.stringify({ model, messages, stream: true }),
});
const reader = reply.body.getReader();
const decoder = new TextDecoder();
for (let part = await reader.read(); !part.done; part = await reader.read()) {
  show(decoder.decode(part.value, { stream: true }));
}
```

Service `core` kiểm tra lời gọi theo thứ tự sau:

1. Access token được cấp cho chính ứng dụng. Nghĩa là client của access token trùng tên ứng dụng.
2. Ứng dụng đã được cài đặt và có khai service.
3. Người gọi có ít nhất một role của ứng dụng.
4. Phương thức và đường dẫn khớp một lời gọi trong `calls`. Đường dẫn chỉ gồm chữ cái không dấu, chữ số và các dấu `.`, `_`, `~`, `-`, `/`. Đường dẫn có một cấp là `.` hoặc `..` bị từ chối.
5. File `.env` đã có khóa của service.
6. Người gọi chưa dùng hết số lời gọi trong một phút theo trường `limit`. Mỗi người dùng được đếm riêng.

Lời gọi chỉ mang tới service các header `Accept`, `Accept-Language`, `Content-Type` và `Last-Event-ID` của trình duyệt. Header `Authorization`, cookie và các header khác của trình duyệt không tới service. Service `core` tự đặt header `Host`, `User-Agent`, `Content-Length`, `Accept-Encoding` với giá trị `identity`, cùng header mang khóa.

Nội dung trả về được chuyển tới trình duyệt từng phần ngay khi service `core` nhận được, kể cả các dòng chú thích bắt đầu bằng `:` của Server-Sent Events. Mã trả về của service được giữ nguyên, trừ mã 401. Mã 401 của service cho biết service từ chối khóa. Ứng dụng nhận mã 502 thay cho mã này, để không nhầm với access token của người dùng hết hạn. Trình duyệt chỉ nhận các header `Content-Type`, `Content-Length`, `Content-Encoding`, `Content-Language` và `Retry-After` của service. Service `core` thêm các header `Cache-Control: no-store`, `X-Content-Type-Options: nosniff` và `Content-Security-Policy: sandbox`. Service `core` không đi theo chuyển hướng của service bên ngoài.

Khi trình duyệt ngắt kết nối, service `core` ngắt luôn kết nối tới service bên ngoài. Do đó, service AI dừng sinh câu trả lời khi người dùng đóng trang.

## Giới hạn và mã lỗi

- Nội dung của lời gọi tối đa 1 MB, bằng giới hạn của [tường lửa ứng dụng web](../admin/waf.md).
- Tường lửa ứng dụng web không kiểm tra body của lời gọi, nên ứng dụng gửi được ảnh dạng data URL tới service AI. Đường dẫn, query và header của lời gọi vẫn được kiểm tra.
- Service `core` chờ kết nối tới mỗi địa chỉ của service tối đa 10 giây.
- Sau khi gửi lời gọi, service `core` chờ mỗi phần trả về tối đa 240 giây. Do đó, lời gọi trả kết quả từng phần có thể kéo dài hơn 240 giây.

| Mã | Ý nghĩa |
|---|---|
| 401 | Thiếu access token hoặc access token không hợp lệ |
| 403 | Access token không được cấp cho ứng dụng, người gọi không có role của ứng dụng, hoặc lời gọi không được khai báo |
| 404 | Ứng dụng chưa được cài đặt hoặc không khai báo service |
| 413 | Nội dung của lời gọi lớn hơn 1 MB |
| 429 | Người gọi đã dùng hết số lời gọi trong một phút. Header `Retry-After` cho biết số giây phải chờ |
| 502 | Không phân giải được tên máy, địa chỉ của service bị chặn, không kết nối được, mất kết nối hoặc service từ chối khóa |
| 503 | File `.env` chưa có khóa của service |
| 504 | Service không nhận kết nối hoặc không trả lời kịp |

Lỗi do service `core` trả về có dạng `{"detail": "..."}`. Mã 429 của chính service được chuyển nguyên cho ứng dụng, kèm header `Retry-After` nếu có.

## Service trong mạng nội bộ

Service `core` chỉ gọi tới địa chỉ IP công khai. Lõi không gọi tới địa chỉ loopback, link-local, multicast, địa chỉ dành riêng và các mạng mà service `core` nối trực tiếp. Quy tắc này áp dụng cả khi tên máy của service trỏ tới các địa chỉ đó. Do đó, ứng dụng không gọi được etcd, PostgreSQL hay service khác của lõi.

Để gọi một service trong mạng nội bộ, ví dụ máy chạy Ollama ở địa chỉ `192.168.1.50`, quản trị viên khai dải mạng trong file `.env` rồi chạy `saigonos up`:

```
SAIGONOS_SERVICE_NETWORKS=192.168.1.50/32
```

Giá trị gồm các dải mạng dạng CIDR, cách nhau bằng dấu phẩy. Lõi vẫn chặn loopback, link-local và mạng của các service lõi, kể cả khi các dải này có trong danh sách. Lệnh `saigonos doctor` báo lỗi khi danh sách có giá trị không phải dải mạng, hoặc có dải mạng mà lõi luôn chặn.

## Lời gọi được ghi lại

Mỗi lời gọi được chuyển đi có một dòng trong bảng `core.external_calls`. Dòng này ghi ứng dụng, service, người gọi, phương thức, đường dẫn, số byte gửi đi và nhận về, mã trả về, kết quả và thời điểm. Bảng không lưu khóa, header hay nội dung của lời gọi. Mỗi lần dòng được thêm và cập nhật đều được ghi vào [audit log](../admin/audit-log.md).

| Kết quả | Ý nghĩa |
|---|---|
| `completed` | Service đã trả lời xong |
| `disconnected` | Trình duyệt ngắt kết nối trước khi service trả lời xong |
| `failed` | Lời gọi không tới được service hoặc bị ngắt giữa chừng |

Lời gọi bị từ chối trước khi chuyển đi, ví dụ mã 403 hay 429, không có dòng trong bảng này. Lệnh `saigonos remove phong-may --purge` xóa các dòng của ứng dụng `phong-may`.
