<!-- SPDX-License-Identifier: Apache-2.0 -->
# Khóa và mật khẩu

OpenBao lưu các khóa mà quản trị viên nhập dưới dạng mã hóa: khóa của [service bên ngoài](../apps/external-services.md), token của bot Telegram và mật khẩu của máy chủ SMTP. Chỉ service `core` đọc được các khóa này. Trình duyệt, ứng dụng và audit log không nhận giá trị của khóa.

## Nhập và đổi khóa

Trang "Khóa và mật khẩu" của [console](console.md) hiện mọi khóa mà các ứng dụng đã cài đặt cần, cùng cấu hình Telegram và email. Trang này có các việc sau:

- Nhập, đổi hoặc xóa khóa của một ứng dụng. Hệ thống dùng giá trị mới ngay, không phải khởi động lại.
- Cấu hình [Telegram và email](notifications.md), rồi gửi thử một tin.
- Xem ai đã đổi khóa và đổi lúc nào. OpenBao giữ 10 bản gần nhất của mỗi khóa. Nút "Dùng lại" đưa một bản cũ về làm bản đang dùng, kể cả sau khi khóa bị xóa.

![Trang Khóa và mật khẩu của console](../assets/console/console-keys.png)

Giá trị đã lưu không được hiện lại. Mỗi lần đổi khóa được ghi vào bảng `core.key_changes` và vào [audit log](audit-log.md), gồm tên khóa, số của bản, người đổi và thời điểm.

Mỗi ứng dụng chỉ dùng được khóa của chính mình. Khóa của ứng dụng bị xóa hẳn khi ứng dụng bị gỡ bằng lệnh như `saigonos remove phong-may --purge`.

## Nhập khóa bằng file `.env`

Khi cài đặt bằng script, khóa có thể được ghi vào file `.env` của thư mục làm việc. Lệnh `saigonos up` chuyển các giá trị sau vào OpenBao, rồi xóa chúng khỏi file `.env`:

- Khóa mà các ứng dụng trong thư mục `apps` đã khai báo. Lệnh cài đặt ứng dụng cũng chuyển khóa của ứng dụng đó.
- Các giá trị `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_TOPIC_ID` và `TELEGRAM_RECEIVE`.
- Các giá trị bắt đầu bằng `SMTP_`.

Giá trị mới thay giá trị đang lưu. Cấu hình sai thì vẫn nằm lại trong file `.env` và lệnh in lý do. Lệnh `saigonos doctor` báo lỗi khi file `.env` còn khóa chưa được chuyển.

## File khóa mở OpenBao

Lệnh `saigonos init` tạo file `openbao/unseal.key` trong thư mục làm việc. OpenBao dùng file này để mở dữ liệu mỗi khi khởi động, nên hệ thống tự chạy lại sau khi máy chủ khởi động lại.

Hãy giữ riêng một bản của file này, ví dụ trong phần mềm quản lý mật khẩu. File gồm 64 chữ số hệ 16. [Gói sao lưu](backup.md) không có file này, nên người lấy được gói không đọc được các khóa. Khi mất file và không còn bản nào, dữ liệu trong OpenBao không mở lại được và mọi khóa phải được nhập lại.

Người có quyền root trên máy chủ đọc được cả file khóa và dữ liệu của OpenBao. Do đó, cách lưu này bảo vệ bản sao lưu, ổ cứng bị lấy riêng phần dữ liệu và file `.env` bị gửi nhầm. Cách lưu này không bảo vệ máy chủ đã bị chiếm quyền root.

Thư mục `openbao` còn hai file `setup.secret` và `core.secret`. Service `secrets` và service `core` dùng hai file này để đăng nhập OpenBao. Hai file được tính từ file `unseal.key`, nên không cần giữ riêng.

Lệnh `saigonos init` dừng khi file `unseal.key` bị mất hoặc không phải file của hệ thống. Khi đó, chép bản đã giữ riêng vào đúng chỗ rồi chạy lại lệnh. Khi không còn bản nào, làm theo các bước sau để bắt đầu với OpenBao trống. `saigonos_openbao-data` có phần đầu là tên của thư mục làm việc.

```bash
cd ~/saigonos
docker compose down
docker volume rm saigonos_openbao-data
rm -f openbao/unseal.key
sed -i '/^OPENBAO_KEY_ID=/d' .env
saigonos init
saigonos up
```
