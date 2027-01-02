<!-- SPDX-License-Identifier: Apache-2.0 -->
# Khóa và mật khẩu

OpenBao lưu hai nhóm giá trị dưới dạng mã hóa:

- Khóa mà quản trị viên nhập: khóa của [service bên ngoài](../apps/external-services.md), token của bot Telegram và mật khẩu của máy chủ SMTP. Chỉ service `core` đọc được các khóa này.
- Mật khẩu giữa các service, ví dụ mật khẩu mà service `core` dùng để đăng nhập PostgreSQL. Hệ thống tự tạo các mật khẩu này khi cài đặt. Mỗi service chỉ đọc được mật khẩu mà nó dùng.

Trình duyệt, ứng dụng, audit log, file `.env` và cấu hình của container đều không có các giá trị này. Hai nhóm được quản lý ở trang "Khóa và mật khẩu" của [console](console.md).

## Nhập và đổi khóa

Trang "Khóa và mật khẩu" hiện mọi khóa mà các ứng dụng đã cài đặt cần, cùng cấu hình Telegram và email. Trang này có các việc sau:

- Nhập, đổi hoặc xóa khóa của một ứng dụng. Hệ thống dùng giá trị mới ngay, không phải khởi động lại.
- Cấu hình [Telegram và email](notifications.md), rồi gửi thử một tin.
- Xem ai đã đổi khóa và đổi lúc nào. OpenBao giữ 10 bản gần nhất của mỗi khóa. Nút "Dùng lại" đưa một bản cũ về làm bản đang dùng, kể cả sau khi khóa bị xóa.

![Trang Khóa và mật khẩu của console](../assets/console/console-keys.png)

Giá trị đã lưu không được hiện lại. Mỗi lần đổi khóa được ghi vào bảng `core.key_changes` và vào [audit log](audit-log.md), gồm tên khóa, số của bản, người đổi và thời điểm.

Mỗi ứng dụng chỉ dùng được khóa của chính mình. Khóa của ứng dụng bị xóa hẳn khi ứng dụng bị gỡ bằng lệnh như `saigonos remove phong-may --purge`.

## Mật khẩu giữa các service

Mục "Mật khẩu giữa các service" của trang liệt kê từng mật khẩu, các service dùng nó và lần đổi gần nhất. Nút "Đổi" thay một mật khẩu bằng giá trị ngẫu nhiên mới. Nút "Đổi tất cả" thay mọi mật khẩu. Các service dùng mật khẩu vừa đổi tự chạy lại. Khi đổi tất cả, hệ thống gián đoạn khoảng một phút, nên đổi ngoài giờ làm việc.

![Mục Mật khẩu giữa các service của console](../assets/console/console-passwords.png)

Hệ thống tự đổi được mọi mật khẩu theo chu kỳ 30, 90, 180 hoặc 365 ngày. Khi tới hạn, việc đổi chạy lúc 3 giờ sáng. Nếu bị lỗi, hệ thống thử lại mỗi 15 phút cho tới 4 giờ, rồi thử tiếp vào đêm sau. Trang hiện thông báo khi lần đổi gần nhất không thành công, kèm đường dẫn tới lý do.

Trên máy chủ, các việc này được làm bằng những lệnh sau:

```bash
saigonos keys list
saigonos keys show KEYCLOAK_ADMIN_PASSWORD
saigonos keys rotate CORE_DB_PASSWORD
saigonos keys rotate --all
```

Lệnh `list` in tên và công dụng của từng mật khẩu. Lệnh `show` in giá trị của một mật khẩu, dùng khi cần đăng nhập vào [trang quản trị](../install.md#truy-cập-hệ-thống) của từng service. Lệnh `rotate` đổi mật khẩu như hai nút trên console.

### Đặt lại mật khẩu

PostgreSQL, Keycloak và Operaton giữ mật khẩu trong dữ liệu của chúng. Nếu mật khẩu bị đổi ngay tại đó, giá trị này khác giá trị trong OpenBao và hệ thống không khởi động được. Ví dụ, lỗi này xảy ra khi đổi mật khẩu của tài khoản `admin` trong Admin Console của realm master. Lệnh sau khởi động lại hệ thống và đặt lại mật khẩu theo giá trị trong OpenBao:

```bash
saigonos keys reset
```

Để dùng mật khẩu tự chọn, ghi giá trị vào file `.env` rồi chạy lệnh trên. Ví dụ:

```bash
echo 'KEYCLOAK_ADMIN_PASSWORD=Mat-khau-tu-chon-1' >> ~/saigonos/.env
saigonos keys reset
```

## Nhập khóa bằng file `.env`

Khi cài đặt bằng script, khóa có thể được ghi vào file `.env` của thư mục làm việc. Lệnh `saigonos up` chuyển các giá trị sau vào OpenBao, rồi xóa chúng khỏi file `.env`:

- Khóa mà các ứng dụng trong thư mục `apps` đã khai báo. Lệnh cài đặt ứng dụng cũng chuyển khóa của ứng dụng đó.
- Các giá trị `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_TOPIC_ID` và `TELEGRAM_RECEIVE`.
- Các giá trị bắt đầu bằng `SMTP_`.
- Mật khẩu giữa các service, ở lần khởi động đầu tiên hoặc khi cập nhật từ phiên bản trước 1.17.

Giá trị mới thay giá trị đang lưu. Cấu hình sai thì vẫn nằm lại trong file `.env` và lệnh in lý do. Lệnh `saigonos doctor` báo lỗi khi file `.env` còn khóa chưa được chuyển.

## File khóa mở OpenBao

Lệnh `saigonos init` tạo file `openbao/unseal.key` trong thư mục làm việc. OpenBao dùng file này để mở dữ liệu mỗi khi khởi động, nên hệ thống tự chạy lại sau khi máy chủ khởi động lại.

Hãy giữ riêng một bản của file này, ví dụ trong phần mềm quản lý mật khẩu. File gồm 64 chữ số hệ 16. [Gói sao lưu](backup.md) không có file này, nên người lấy được gói không đọc được khóa và mật khẩu.

Người có quyền root trên máy chủ đọc được cả file khóa và dữ liệu của OpenBao. Do đó, cách lưu này bảo vệ bản sao lưu, ổ cứng bị lấy riêng phần dữ liệu và file `.env` bị gửi nhầm. Cách lưu này không bảo vệ máy chủ đã bị chiếm quyền root.

Thư mục `openbao` còn các file `.secret`. Các service `secrets`, `agent`, `core` và `installer` dùng những file này để đăng nhập OpenBao. Chúng được tính từ file `unseal.key`, nên không cần giữ riêng.

### Khi mất file khóa

Lệnh `saigonos init` và `saigonos up` dừng khi file `unseal.key` bị mất hoặc không phải file của hệ thống. Khi đó, chép bản đã giữ riêng vào đúng chỗ rồi chạy lại lệnh. Khi không còn bản nào, dữ liệu trong OpenBao không mở lại được. Lệnh sau tạo file khóa và kho OpenBao mới:

```bash
saigonos keys reset --new-openbao-key
```

Mật khẩu giữa các service được tạo lại. Cơ sở dữ liệu, file và các ứng dụng được giữ nguyên. Khóa của ứng dụng, cấu hình Telegram và email phải được nhập lại trên console.
