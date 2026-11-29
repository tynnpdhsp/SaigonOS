<!-- SPDX-License-Identifier: Apache-2.0 -->
# Dịch vụ bên ngoài

Ứng dụng gọi được dịch vụ bên ngoài, ví dụ một API AI, mà khóa API không tới trình duyệt. Ứng dụng khai dịch vụ trong bản khai báo. Quản trị viên đặt khóa trong file `.env`. Service `core` gắn khóa vào lời gọi rồi chuyển lời gọi đi. Lõi không đọc và không sửa nội dung của lời gọi.

## Khai báo dịch vụ

Ví dụ, ứng dụng mẫu `phong-may` khai một dịch vụ AI trong bản khai báo:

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
| `name` | Có | Tên dịch vụ, viết theo quy tắc của tên ứng dụng |
| `url` | Có | Địa chỉ gốc của dịch vụ, bắt đầu bằng `https://` hoặc `http://`, có thể kèm đường dẫn |
| `key` | Có | Tên biến chứa khóa trong file `.env` |
| `header` | Có | Header mang khóa, ví dụ `Authorization` hoặc `X-Api-Key` |
| `prefix` | Không | Phần đặt trước khóa trong header, ví dụ `Bearer `. Mặc định để trống |
| `calls` | Có | Các lời gọi được chuyển tới dịch vụ, tối đa 20 lời gọi. Mỗi lời gọi gồm phương thức `method` và đường dẫn `path` |
| `limit` | Không | Số lời gọi tối đa mỗi phút của một người dùng, từ 1 đến 600. Mặc định là 20 |

Phần khai báo tuân theo các quy tắc sau:

- Mỗi ứng dụng khai tối đa 10 dịch vụ. Tên dịch vụ không được khai báo hai lần.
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

Khi chưa có khóa, dịch vụ ở trạng thái tắt và ứng dụng vẫn chạy. Lệnh `saigonos doctor` ghi trạng thái của từng dịch vụ, ví dụ:

```text
BÌNH THƯỜNG    Dịch vụ phong-may/ai    đang tắt vì file .env chưa có khóa PHONG_MAY_AI_KEY
```

Khi file `.env` đã có khóa nhưng service `core` chưa nhận khóa, dòng này báo lỗi và nhắc chạy `saigonos up`.
