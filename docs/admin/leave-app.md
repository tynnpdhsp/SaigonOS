<!-- SPDX-License-Identifier: Apache-2.0 -->
# Tạo ứng dụng nghỉ phép

Trang này hướng dẫn tạo một ứng dụng nghỉ phép dùng được thật, làm trong khoảng 30 phút và không viết code. Nhân viên gửi đơn, trưởng phòng duyệt, đơn trên 3 ngày thì thêm giám đốc duyệt. Ứng dụng có lịch nghỉ, trang chủ có biểu đồ và đơn in ra giấy.

Cần có tài khoản quản trị vào được [console](console.md). Mọi thay đổi được tự lưu, và chỉ người soạn thấy cho tới khi phát hành. Làm sai thì bấm Hoàn tác ở góc trên.

## 1. Tạo bản nháp

1. Ở trang Ứng dụng của console, bấm Tạo ứng dụng.
2. Nhập tên Nghỉ phép, chọn Trang trắng, rồi bấm Bắt đầu soạn.

## 2. Đặt các vai trò

Mở mục Vai trò và quyền. Đổi tên hai vai trò có sẵn thành Nhân viên và Trưởng phòng, rồi bấm Thêm vai trò và nhập Giám đốc.

## 3. Tạo bảng Đơn nghỉ

1. Mở mục Dữ liệu, bấm Thêm bảng và đặt tên bảng là Đơn nghỉ.
2. Bảng mới có sẵn một trường tên là Tên. Bấm vào trường này, đổi tên thành Số đơn và đổi loại dữ liệu thành Mã tự tăng.
3. Bấm Thêm trường để thêm từng trường sau, theo thứ tự:

| Tên trường | Loại | Cài đặt |
|---|---|---|
| Loại nghỉ | Chọn một | Thêm ba lựa chọn Phép năm, Nghỉ ốm, Việc riêng. Chọn Bắt buộc nhập |
| Từ ngày | Ngày | Bắt buộc nhập |
| Đến ngày | Ngày | Bắt buộc nhập |
| Số ngày nghỉ | Số thập phân | Đơn vị là ngày. Bắt buộc nhập |
| Lý do | Đoạn văn | Bắt buộc nhập |

4. Ở phần Quy tắc khi nhập bên dưới, chọn Điều kiện phải đạt. Nhập câu báo Đến ngày không được trước từ ngày. Đặt điều kiện Đến ngày, không trước, trường khác, Từ ngày.

![Các trường của bảng Đơn nghỉ](../assets/console/leave-fields.png)

## 4. Đặt quyền

Mở lại mục Vai trò và quyền. Ở dòng Đơn nghỉ, chọn quyền cho từng vai trò:

| Vai trò | Quyền | Kết quả |
|---|---|---|
| Nhân viên | Dòng của mình | Gửi đơn và chỉ thấy đơn của mình |
| Trưởng phòng | Dòng của đơn vị mình | Thấy đơn của người cùng phòng |
| Giám đốc | Chỉ xem | Thấy mọi đơn |

## 5. Đặt hai cấp duyệt

1. Mở mục Quy trình và chọn Duyệt hai cấp.
2. Người duyệt cấp một là Trưởng phòng cùng đơn vị với người tạo. Người duyệt cấp hai là Giám đốc.
3. Chọn Cấp hai chỉ duyệt khi vượt một mức. Khi trường là Số ngày nghỉ, lớn hơn là 3.
4. Bấm Dùng quy trình này.

Hình vẽ hiện các bước của đơn. Bấm vào ô Chờ trưởng phòng duyệt để đặt hạn xử lý, ví dụ sau 2 ngày làm việc.

![Quy trình hai cấp của đơn nghỉ](../assets/console/leave-flow.png)

## 6. Thêm lịch nghỉ và trang chủ

1. Mở mục Màn hình, chọn bảng Đơn nghỉ rồi bấm Lịch ở phần Thêm màn hình.
2. Đặt tên màn hình là Lịch nghỉ. Ở ô Chữ hiện trên lịch, chọn Người tạo.
3. Chọn Trang chủ ở danh sách bên trái. Bấm Số liệu, đặt tên Đơn chờ duyệt, thêm điều kiện Trạng thái là Chờ trưởng phòng duyệt, bấm hoặc… rồi chọn Chờ giám đốc duyệt.
4. Bấm Biểu đồ, đặt tên Ngày nghỉ theo tháng. Cách tính là Cộng, trường được tính là Số ngày nghỉ, trục ngang là Từ ngày, từng tháng.

## 7. Soạn đơn in ra giấy

Mở mục Mẫu in và chọn Đơn. Mẫu có sẵn Quốc hiệu, tên đơn, nội dung lấy từ các trường và chữ ký. Sửa câu chữ trong phần Đoạn chữ nếu cần. Chữ trong ngoặc vuông, ví dụ `[Người tạo]`, được thay bằng dữ liệu của đơn khi in.

## 8. Xem thử

1. Mở mục Xem thử và chọn vai trò Nhân viên. Bấm Đơn nghỉ trên menu, bấm Thêm đơn nghỉ, nhập đơn rồi bấm Lưu và gửi duyệt.
2. Đổi vai trò sang Trưởng phòng. Trang Chờ tôi xử lý có đơn vừa gửi. Mở đơn và bấm Duyệt.
3. Mở đơn đã duyệt và bấm In.

Dữ liệu ở đây chỉ để thử và nằm trong trình duyệt.

![Trưởng phòng xem các đơn đang chờ](../assets/console/leave-preview.png)

## 9. Phát hành và chọn người dùng

1. Mở mục Phát hành. Trang này liệt kê những gì sẽ được tạo. Bấm Phát hành.
2. Console mở trang của ứng dụng. Ở phần Vai trò và người dùng, bấm Thêm người ở từng vai trò rồi chọn người.
3. Ở trang [Người dùng](console.md#quản-lý-người-dùng), đặt đơn vị cho từng người. Trưởng phòng chỉ duyệt đơn của người cùng đơn vị.

Sau tối đa 1 phút, người dùng mở địa chỉ của hệ thống, đăng nhập và thấy ứng dụng Nghỉ phép ở [trang cổng](configuration.md#trang-cổng-và-ứng-dụng-mặc-định).

## Làm tiếp

- Sửa ứng dụng sau khi phát hành: xem mục [Sửa ứng dụng đang dùng](app-builder.md#sửa-ứng-dụng-đang-dùng).
- Tính số ngày phép còn lại của từng người: mở mẫu Nghỉ phép có sẵn để xem cách làm với bảng Ngày phép năm.
