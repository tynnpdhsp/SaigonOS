<!-- SPDX-License-Identifier: Apache-2.0 -->
# Mật khẩu, đăng nhập sai và sự kiện đăng nhập

Realm `saigonos` của Keycloak có sẵn chính sách mật khẩu, giới hạn số lần đăng nhập sai và lưu sự kiện đăng nhập. Các giá trị mặc định được chọn theo các mục xác thực, kiểm soát truy cập và nhật ký hệ thống của ứng dụng trong TCVN 11930:2017. Tiêu chuẩn này chỉ quy định thời gian lưu nhật ký, tối thiểu 03 tháng ở cấp độ 3. Các con số còn lại do cơ quan tự đặt trong quy chế an toàn thông tin.

| Thiết lập | Giá trị mặc định | Nơi đổi trong Admin Console của realm `saigonos` |
|---|---|---|
| Mật khẩu | Tối thiểu 8 ký tự, có chữ hoa, chữ thường, chữ số và ký tự đặc biệt, không trùng tên đăng nhập | Authentication, thẻ Policies, mục Password policy |
| Đổi mật khẩu | Sau 90 ngày, người dùng phải đặt mật khẩu mới khi đăng nhập | Authentication, thẻ Policies, mục Password policy |
| Đăng nhập sai | Sau 5 lần sai, tài khoản bị khóa tạm 15 phút | Realm settings, thẻ Security defenses, mục Brute force detection |
| Sự kiện đăng nhập | Lưu 365 ngày | Realm settings, thẻ Events, mục User events settings |
| Sự kiện quản trị | Lưu 365 ngày, kèm nội dung thay đổi | Realm settings, thẻ Events, mục Admin events settings |
| Hết phiên | Sau 30 phút không thao tác, người dùng phải đăng nhập lại | Realm settings, thẻ Sessions, mục SSO Session Idle |

Lõi đặt các giá trị này ở lần chạy `saigonos up` đầu tiên từ phiên bản 1.3.0. Thiết lập mà quản trị viên đã đổi trước đó được giữ nguyên. Sau lần đặt này, lõi không đổi lại các thiết lập trong bảng, kể cả khi quản trị viên tắt lưu sự kiện.

Mật khẩu không đạt chính sách bị từ chối, cả khi người dùng tự đổi lẫn khi quản trị viên đặt bằng Admin Console hay lệnh `kcadm.sh`. Đăng nhập sai liên tiếp quá nhanh, cách nhau dưới 1 giây, cũng làm tài khoản bị khóa tạm 1 phút. Để mở khóa sớm, trong Admin Console chọn Users, chọn người dùng rồi tắt Temporarily locked.

Sự kiện đăng nhập ghi các lần đăng nhập, đăng xuất và đăng nhập lỗi của mọi người dùng, cùng các lần đổi mật khẩu hay cài đặt OTP. Sự kiện quản trị ghi mọi thay đổi người dùng, role, client và thiết lập của realm qua Admin Console hay Admin REST API. Mật khẩu không được ghi vào sự kiện. Để xem, trong Admin Console chọn Events, rồi chọn thẻ User events hoặc Admin events.

## Ngôn ngữ

Realm `saigonos` chỉ hỗ trợ tiếng Việt. Do đó, trang đăng nhập và trang tài khoản của Keycloak hiện tiếng Việt với mọi ngôn ngữ của trình duyệt. Realm tạo bằng phiên bản trước 1.4.1 còn hỗ trợ cả tiếng Anh, nên trình duyệt đặt tiếng Anh lên đầu nhận trang tiếng Anh. Lõi đặt realm này chỉ còn tiếng Việt ở lần chạy `saigonos up` đầu tiên từ phiên bản 1.4.1. Realm mà quản trị viên đã đổi ngôn ngữ trước đó được giữ nguyên.

Để thêm ngôn ngữ, trong Admin Console chọn Realm settings, thẻ Localization, rồi thêm vào Supported locales. Sau lần đặt trên, lõi không đổi lại thiết lập này.

## Font

Trang đăng nhập, trang tài khoản và Admin Console của realm `saigonos` dùng theme `saigonos`. Theme này kế thừa theme gốc của Keycloak và chỉ đổi font sang Be Vietnam Pro, một font có đủ chữ tiếng Việt theo giấy phép OFL-1.1. Font Red Hat của theme gốc thiếu các chữ như ả, ậ, ứ, ộ, nên trình duyệt phải vẽ các chữ này bằng một font khác. Font được tải từ npm khi build image của Keycloak, như ghi trong [DEPENDENCIES.md](https://github.com/tynnpdhsp/SaigonOS/blob/main/DEPENDENCIES.md). Admin Console của realm `master` vẫn dùng theme gốc.

Realm tạo bằng phiên bản trước 1.4.3 được đặt theme này ở lần chạy `saigonos up` đầu tiên từ phiên bản 1.4.3. Trang mà quản trị viên đã chọn theme khác được giữ nguyên. Để đổi theme, trong Admin Console chọn Realm settings, thẻ Themes. Sau lần đặt trên, lõi không đổi lại thiết lập này.
