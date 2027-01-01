<!-- SPDX-License-Identifier: Apache-2.0 -->
# Cấu hình

Cấu hình được đặt bằng các tùy chọn của lệnh `saigonos init`. Lệnh này chạy lại được nhiều lần. Các dòng được thêm bằng tay vào file `.env` được giữ nguyên. Sau khi đổi cấu hình, chạy `saigonos up` để áp dụng.

| Tùy chọn | Mặc định | Ý nghĩa |
|---|---|---|
| `--home` | `~/saigonos` | Thư mục làm việc. Có thể đặt bằng biến môi trường `SAIGONOS_HOME` |
| `--http-host` | `127.0.0.1` | Địa chỉ IP mà cổng HTTP của API Gateway lắng nghe. Giá trị mặc định chỉ cho truy cập từ chính máy cài đặt |
| `--http-port` | `9080` | Cổng HTTP của API Gateway |
| `--admin-port` | `9180` | Cổng quản trị của APISIX |
| `--keycloak-port` | `9280` | Cổng của Keycloak, dùng cho Admin Console của realm master |
| `--seaweedfs-port` | `9380` | Cổng Admin UI của SeaweedFS |
| `--centrifugo-port` | `9480` | Cổng API của server và Admin web của Centrifugo |
| `--url` | `http://localhost:9080` | Địa chỉ mà người dùng truy cập hệ thống |
| `--max-file-size` | `10` | Dung lượng tối đa của một file tải lên, tính bằng MB, từ 1 đến 100. API Gateway từ chối lời gọi có nội dung lớn hơn |
| `--caddy`, `--no-caddy` | Tắt | Bật hoặc tắt Caddy, như ở trang [Triển khai lên máy chủ](deploy.md) |
| `--monitoring`, `--no-monitoring` | Tắt | Bật hoặc tắt [giám sát](monitoring.md) |
| `--default-app` | Tắt | Tên [ứng dụng mặc định](#trang-cổng-và-ứng-dụng-mặc-định). Địa chỉ gốc của hệ thống chuyển tới giao diện của ứng dụng này |

Bốn cổng quản trị của APISIX, Keycloak, SeaweedFS và Centrifugo chỉ mở trên địa chỉ `127.0.0.1`. Cổng HTTP không được trùng các cổng 7085, 9090, 9091, 9180 và 9443. APISIX dùng các cổng này bên trong container.

Một số giá trị không có tùy chọn riêng mà được ghi thẳng vào file `.env`. Các giá trị này gồm:

- Dải mạng được mở [trang quản trị](access-rules.md#trang-quản-trị).
- Chế độ của [tường lửa ứng dụng web](waf.md#chế-độ-chỉ-ghi-log).
- [Múi giờ](#múi-giờ) của hệ thống.
- Dải [mạng nội bộ](../apps/external-services.md#service-trong-mạng-nội-bộ) mà service bên ngoài được phép nằm trong đó.

File `.env` không chứa mật khẩu. Mật khẩu giữa các service được lưu trong OpenBao. Khóa của service bên ngoài, cấu hình Telegram và email được nhập trên console. Trang [Khóa và mật khẩu](keys.md) trình bày cả hai nhóm.

Ví dụ, để đổi cổng HTTP thành 8080:

```bash
saigonos init --http-port 8080
saigonos up
```

Ví dụ, để các máy khác trong mạng nội bộ truy cập được hệ thống qua địa chỉ `192.168.1.10` của máy cài đặt:

```bash
saigonos init --http-host 0.0.0.0 --url http://192.168.1.10:9080
saigonos up
```

Cách này chỉ nên dùng trong mạng nội bộ đáng tin cậy, vì kết nối HTTP không được mã hóa. API Gateway cũng tin header `X-Forwarded-For` do máy trong mạng nội bộ gửi tới. Do đó, một máy trong mạng nội bộ có thể khai báo địa chỉ IP khác với địa chỉ thật. Keycloak chỉ nhận kết nối HTTP từ địa chỉ IP trong mạng nội bộ. Để phục vụ người dùng qua Internet, làm theo trang [Triển khai lên máy chủ](deploy.md).

Khi đổi địa chỉ truy cập, chạy lại lệnh `saigonos init` với tùy chọn `--url` rồi chạy `saigonos up`. Lệnh `saigonos init` cập nhật cả cấu hình của Centrifugo theo địa chỉ mới. Do đó, sau khi sửa tay dòng `SAIGONOS_URL` của file `.env`, cũng cần chạy lại lệnh `saigonos init`.

## Trang cổng và ứng dụng mặc định

Địa chỉ gốc của hệ thống chuyển tới trang cổng tại `/portal/`. Sau khi đăng nhập, trang cổng liệt kê các ứng dụng mà người dùng có vai trò. Vai trò vừa gán trong Admin Console của Keycloak hiện ở trang cổng sau tối đa một phút.

Tùy chọn `--default-app` của lệnh `saigonos init` chọn một ứng dụng đã cài đặt và có giao diện. Sau đó, địa chỉ gốc chuyển tới giao diện của ứng dụng này thay cho trang cổng. Ví dụ, để mở ứng dụng mẫu phòng máy khi người dùng gõ địa chỉ của hệ thống:

```bash
saigonos init --default-app phong-may
saigonos up
```

Sau hai lệnh trên, địa chỉ `https://dx.example.com/` chuyển tới `https://dx.example.com/apps/phong-may/`. Lệnh `saigonos init` ghi tên ứng dụng vào giá trị `SAIGONOS_DEFAULT_APP` của file `.env`. Để tắt, chạy `saigonos init --default-app ""` rồi `saigonos up`.

Khi có ứng dụng mặc định, dòng "Trang cổng" trong kết quả của lệnh `saigonos doctor` được thay bằng dòng "Địa chỉ gốc". Dòng này báo lỗi khi ứng dụng mặc định chưa được cài đặt, không có giao diện, hoặc địa chỉ gốc chưa chuyển tới giao diện của ứng dụng.

## Khởi động và dừng

Hai lệnh `saigonos up` và `saigonos down` gọi Docker Compose trong thư mục làm việc. Có thể dùng trực tiếp các lệnh Docker Compose tương ứng:

| Thao tác | Lệnh `saigonos` | Lệnh Docker Compose trong `~/saigonos` |
|---|---|---|
| Khởi động | `saigonos up` | `docker compose up -d --wait` rồi `docker compose run --rm apps apply --all` |
| Dừng và giữ dữ liệu | `saigonos down` | `docker compose down` |
| Dừng và xóa dữ liệu | `saigonos down --volumes` | `docker compose down --volumes` |

Khi máy chủ đang tải nặng, một service có thể thoát hoặc trả lời chậm trong lúc khởi động. Do đó, khi các service chưa khởi động xong ở lần đầu, lệnh `saigonos up` chờ các service ổn định, tối đa 90 giây, rồi thử lại một lần. Lệnh `docker compose up` không tự thử lại.

Sau khi các service sẵn sàng, lệnh `saigonos up` cài đặt lại mọi ứng dụng đã cài đặt. Do đó, phần của ứng dụng bị sửa tay trên Keycloak, APISIX hay Operaton được đặt lại theo bản khai báo.

## Múi giờ

Mọi service chạy theo múi giờ `Asia/Ho_Chi_Minh`. Để dùng múi giờ khác, thêm dòng sau vào file `.env` rồi chạy `saigonos up`:

```
SAIGONOS_TIMEZONE=Asia/Bangkok
```

Giá trị là tên múi giờ trong cơ sở dữ liệu múi giờ IANA. Múi giờ này được dùng cho:

- Giờ ghi trong log của các service. Riêng Loki luôn ghi log theo giờ UTC.
- Ngày giờ mà PostgreSQL trả về, ví dụ trong kết quả của API, và các hàm như `current_date`.
- Biểu thức cron và ngày giờ không ghi múi giờ trong [hẹn giờ](../apps/workflow.md#hẹn-giờ) của Operaton.
- Tháng của dữ liệu trong [hồ dữ liệu](data-lake.md).

Image của APISIX, PostgREST, SeaweedFS, Centrifugo và Socket Proxy không có dữ liệu múi giờ. Mỗi lần chạy `saigonos up`, service `zoneinfo` chép dữ liệu này từ image của PostgreSQL vào volume `zoneinfo` cho các service đó. Khi tên múi giờ không hợp lệ, service `zoneinfo` kết thúc với mã lỗi 1 và lệnh `saigonos up` dừng trước khi khởi động PostgreSQL. Lệnh `docker compose logs zoneinfo` cho biết lý do.

Operaton lưu ngày giờ theo múi giờ của hệ thống mà không ghi kèm múi giờ. Do đó, sau khi đổi múi giờ, hạn của việc, hẹn giờ và lịch sử mà Operaton đã lưu bị lệch đúng bằng độ lệch giữa hai múi giờ. Nên chọn múi giờ trước khi chạy quy trình đầu tiên.
