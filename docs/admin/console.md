<!-- SPDX-License-Identifier: Apache-2.0 -->
# Console quản trị

Console là trang web để quản trị viên [tạo ứng dụng](app-builder.md), cài đặt ứng dụng, chọn vai trò cho người dùng và xem trạng thái hệ thống mà không cần dùng dòng lệnh. Console nằm ở địa chỉ `/console/`, ví dụ http://localhost:9080/console/.

## Đăng nhập

Chỉ tài khoản có realm role `admin` đăng nhập được vào console. Cách tạo tài khoản này được trình bày ở mục [Tạo tài khoản quản trị của realm saigonos](../install.md#tạo-tài-khoản-quản-trị-của-realm-saigonos). Mỗi lần đăng nhập phải nhập mật khẩu và mã OTP, kể cả khi đã đăng nhập vào một trang khác của hệ thống. Khi tài khoản vừa thiết lập OTP, console yêu cầu đăng nhập lại một lần để nhập mã OTP.

Console tuân theo [luật truy cập của trang quản trị](access-rules.md#trang-quản-trị). Do đó, khi `SAIGONOS_ADMIN_NETWORKS` có giá trị, chỉ các dải mạng đã khai báo mở được console.

## Cài đặt và cập nhật ứng dụng từ gói

Trang này nói về ứng dụng do lập trình viên viết và đóng gói. Ứng dụng không cần viết code thì được tạo ngay trên console, như ở trang [Tạo ứng dụng trên console](app-builder.md).

Ứng dụng được tải lên dưới dạng gói `.zip` hoặc `.tar.gz` của thư mục ứng dụng, tối đa 100 MB. File `saigonos-app.json` nằm ở thư mục gốc của gói hoặc trong một thư mục con duy nhất. Khi ứng dụng có bước build giao diện, build giao diện trước khi đóng gói. Các bước cài đặt gồm:

1. Ở trang Ứng dụng, bấm Cài đặt từ gói rồi chọn gói. Lõi quét mã độc gói này trước khi đọc nội dung.
2. Xem kế hoạch. Kế hoạch ghi phiên bản đang dùng và phiên bản mới, thay đổi của [mô hình dữ liệu](../apps/entities.md#thay-đổi-mô-hình), các file SQL sẽ chạy, role, quy trình và các lỗi của gói. Gói có lỗi thì không cài đặt được.
3. Bấm Cài đặt ứng dụng hoặc Cập nhật ứng dụng. Trang hiện từng bước đã làm. Khi cài đặt lỗi, hệ thống giữ bản đang dùng trước đó.

![Kế hoạch cài đặt ứng dụng mẫu phong-may](../assets/console/console-plan.png)

Để cập nhật một ứng dụng, tải lên gói của phiên bản mới theo cùng các bước. Ứng dụng có dùng [service bên ngoài](../apps/external-services.md) cần khóa trong file `.env`. Kế hoạch ghi tên các khóa mới. Khóa được thêm trên máy chủ, rồi chạy lại `saigonos up`.

Kết quả giống khi [cài đặt bằng lệnh trên máy chủ](../apps/manifest.md#cài-đặt-ứng-dụng). Hai cách dùng chung được với nhau.

## Gỡ ứng dụng

Ở trang của ứng dụng, nút Gỡ làm giống [lệnh gỡ ứng dụng](../apps/manifest.md#gỡ-ứng-dụng). Giao diện, API và quy trình của ứng dụng ngừng hoạt động. Dữ liệu, file, role và việc gán role được giữ lại. Cài đặt lại ứng dụng thì dùng tiếp dữ liệu này.

Console không xóa hẳn dữ liệu của ứng dụng. Việc này chỉ làm được trên máy chủ, ví dụ bằng lệnh `saigonos remove phong-may --purge`.

## Quản lý người dùng

Trang Người dùng liệt kê mọi tài khoản cùng đơn vị, email và vai trò. Mỗi tài khoản đăng nhập được mọi ứng dụng mà người đó có vai trò.

- Nút Tạo tài khoản tạo tài khoản mới từ họ tên. Tên đăng nhập và mật khẩu lần đầu được gợi ý sẵn. Người dùng phải đổi mật khẩu này ở lần đăng nhập đầu tiên. Khi email bỏ trống, người dùng tự nhập ở lần đó.
- Đơn vị là phòng, ban của người dùng. Ứng dụng dùng đơn vị để [cấp quyền](../apps/entities.md#quyền), ví dụ trưởng phòng chỉ thấy đơn của phòng mình. Người cùng đơn vị phải có tên đơn vị giống hệt nhau, nên ô này gợi ý các tên đã có.
- Trang của mỗi người có nút sửa thông tin, đặt lại mật khẩu và khóa tài khoản. Người bị khóa bị đăng xuất và không đăng nhập được nữa. Dữ liệu và vai trò của người đó được giữ nguyên.

Việc gán role `admin`, quản lý nhóm và mã OTP được thực hiện trong Admin Console của Keycloak. Nút Mở ở Keycloak ở trang của mỗi người mở trang này.

## Gán role cho người dùng

Trên console, role của ứng dụng được gọi là vai trò. Có hai cách gán:

- Theo ứng dụng: ở trang của ứng dụng, phần Vai trò và người dùng liệt kê người đang có từng vai trò. Nút Thêm người tìm và thêm người khác. Nút có dấu x cạnh tên gỡ người đó khỏi vai trò.
- Theo người dùng: trang Người dùng tìm người dùng theo tên, email hoặc tên đăng nhập. Bấm vào tên để mở trang của một người, chọn các vai trò ở từng ứng dụng rồi bấm Lưu vai trò.

Thay đổi có hiệu lực sau tối đa 1 phút, khi access token của người dùng được cấp lại.

## Trạng thái hệ thống

![Trang Hệ thống của console](../assets/console/console-system.png)

Trang Hệ thống có các thông tin sau:

- Phiên bản SaigonOS và dung lượng ổ cứng còn trống.
- Trạng thái của các service. Mỗi lần mở trang, service `core` gọi thử từng service. Để kiểm tra đầy đủ hơn, chạy lệnh `saigonos doctor` trên máy chủ.
- [Lịch làm việc](#lịch-làm-việc) của đơn vị.
- 20 bản sao lưu mới nhất trong thư mục `backups` của thư mục làm việc. Bản sao lưu được tạo bằng lệnh [`saigonos backup`](backup.md).
- Đường dẫn tới Admin Console của Keycloak, Operaton Cockpit và Grafana, khi [giám sát](monitoring.md) được bật.

### Lịch làm việc

Hạn xử lý tính theo ngày làm việc của các [quy trình duyệt](../apps/entity-workflow.md#hạn-xử-lý) bỏ qua các ngày nghỉ nhập ở đây. Quản trị viên chọn các ngày nghỉ hằng tuần và thêm các ngày nghỉ trong năm. Khi mới cài đặt, lịch chưa có ngày nghỉ nào. Sửa lịch không làm đổi hạn của các dòng đang xử lý.

## Tự động hóa của ứng dụng

Trang của ứng dụng liệt kê các [việc tự động](../apps/automations.md) kèm lần chạy cuối và số lần bị lỗi. Nút Tắt dừng một việc mà không cần phát hành lại ứng dụng. Trang Nhật ký chạy ghi kết quả từng lần chạy trong 90 ngày gần nhất, lọc được theo kết quả. Lần bị lỗi có lý do và nút Chạy lại.

![Nhật ký chạy của các việc tự động](../assets/console/console-runs.png)

## Service installer

Service `core` không có mật khẩu quản trị của PostgreSQL, Keycloak và APISIX. Khi quản trị viên bấm Cài đặt ứng dụng, service `core` ghi yêu cầu kèm access token của quản trị viên vào cơ sở dữ liệu. Service `installer` giữ các mật khẩu này, không mở cổng nào và lấy từng yêu cầu ra thực hiện. Trước khi thực hiện, service `installer` tự kiểm tra access token:

- Chữ ký của Keycloak hợp lệ và token còn hạn lúc gửi yêu cầu.
- Token được cấp cho console, có realm role `admin` và được cấp sau khi nhập mã OTP.

Yêu cầu không đạt các điều kiện trên bị từ chối. Access token bị xóa khỏi cơ sở dữ liệu ngay khi yêu cầu được lấy ra. Mỗi yêu cầu được ghi vào [audit log](audit-log.md) cùng người gửi, không kèm access token. Log của service được xem bằng lệnh sau:

```bash
cd ~/saigonos
docker compose logs --tail 20 installer
```
