<!-- SPDX-License-Identifier: Apache-2.0 -->
# Tạo ứng dụng trên console

Quản trị viên tạo được ứng dụng ngay trên [console](console.md) bằng cách chọn và điền, không cần viết mã. Ứng dụng tạo theo cách này có cơ sở dữ liệu, quyền theo vai trò, API và các màn hình danh sách, chi tiết, thêm, sửa, xóa.

Các bước trên trang này dùng ứng dụng quản lý thiết bị làm ví dụ, gồm phòng, thiết bị và phiếu báo hỏng.

## Bắt đầu

1. Ở trang Ứng dụng của console, bấm Tạo ứng dụng.
2. Đặt tên, ví dụ Quản lý thiết bị. Tên đổi lại được bất cứ lúc nào.
3. Chọn cách bắt đầu rồi bấm Bắt đầu soạn:
   - Trang trắng: tự thêm từng bảng.
   - Mẫu có sẵn: có sẵn bảng, vai trò và dữ liệu mẫu để xem thử.
   - Sao chép một ứng dụng đang có: lấy bảng, trường, vai trò và quyền. Dữ liệu không được chép.

Trang soạn có năm mục là Thông tin, Dữ liệu, Vai trò và quyền, Xem thử và Phát hành. Mọi thay đổi được tự lưu vào bản nháp. Người dùng của ứng dụng chưa thấy gì cho tới khi bản nháp được phát hành. Hai nút Hoàn tác và Làm lại ở góc trên lấy lại các bước vừa làm. Bản nháp đang soạn nằm ở đầu trang Ứng dụng.

![Mục Dữ liệu của trang soạn](../assets/console/builder-data.png)

## Dữ liệu

Mỗi bảng lưu một loại dữ liệu và là một mục trên menu của ứng dụng. Ví dụ, ứng dụng quản lý thiết bị có ba bảng Phòng, Thiết bị và Phiếu báo hỏng.

Bấm Thêm bảng, đặt tên bảng rồi bấm Thêm trường để chọn loại dữ liệu của trường:

| Loại | Dùng cho |
|---|---|
| Chữ ngắn | Tên, tiêu đề. Chọn thêm dạng email, số điện thoại hoặc đường dẫn thì chỉ nhận chữ đúng dạng đó |
| Đoạn văn | Mô tả, ghi chú nhiều dòng |
| Số nguyên, Số thập phân | Số lượng, giá tiền, diện tích. Có thể ghi đơn vị, ví dụ đồng hoặc kg |
| Chọn một, Chọn nhiều | Trạng thái, loại, nhãn. Mỗi lựa chọn có một màu |
| Có hoặc không | Đã xử lý, còn sử dụng |
| Ngày, Ngày và giờ, Giờ | Ngày mua, lúc bắt đầu, giờ mở cửa |
| Liên kết bảng khác | Thiết bị thuộc phòng nào |
| Mã tự tăng | Số phiếu như `DN-2026-0001`, được cấp khi lưu |
| Công thức | Thành tiền, số ngày nghỉ |
| Tính từ bảng khác | Tổng tiền các dòng, số lần mượn |

Bấm vào tên trường để mở phần cài đặt. Mỗi trường đặt được là bắt buộc nhập, không được trùng, có giá trị mặc định và câu gợi ý dưới ô nhập. Kéo biểu tượng sáu chấm để đổi thứ tự trường, hoặc dùng hai nút Chuyển lên và Chuyển xuống. Thứ tự này cũng là thứ tự trên màn hình của ứng dụng.

Trường làm tên của mỗi dòng là chữ hiện ở danh sách và khi bảng khác liên kết tới, ví dụ tên thiết bị.

Phần Tùy chọn khác của mỗi trường có ba cài đặt:

- Bắt đầu một nhóm mới: trường này và các trường sau nằm trong một khung riêng trên form.
- Chỉ hiện khi: trường chỉ hiện khi đạt điều kiện. Ví dụ, Lý do từ chối chỉ hiện khi Trạng thái là Từ chối.
- Ô nhập rộng cả dòng của form.

## Công thức và số liệu tự tính

Các ví dụ từ đây dùng mẫu Đề nghị mua sắm. Mỗi đề nghị có nhiều dòng hàng, mỗi dòng hàng chọn một mặt hàng trong danh mục.

Công thức viết bằng tên trường, ví dụ `[Số lượng] * [Đơn giá]`. Bấm tên trường hoặc tên hàm dưới ô công thức để chèn vào chỗ con trỏ. Công thức dùng được cả trường của bảng đang liên kết, ví dụ `[Mặt hàng.Đơn giá]`. Khi công thức sai, dòng chữ đỏ dưới ô cho biết chỗ cần sửa. Trang [Công thức, bảng con và quy tắc](../apps/entity-logic.md#công-thức) ghi mọi phép tính và hàm.

![Soạn công thức bằng tên trường](../assets/console/builder-formula.png)

Trường Tính từ bảng khác đếm hoặc cộng các dòng đang trỏ tới dòng này. Ví dụ, Tổng tiền của một đề nghị là tổng Thành tiền của các dòng hàng. Người dùng không nhập được các trường tự tính. Hệ thống tính lại mỗi khi dữ liệu thay đổi.

## Bảng con

Khi một phiếu có nhiều dòng chi tiết, tạo một bảng cho các dòng đó rồi chọn bảng cha ở ô Là bảng con của. Các dòng chi tiết được nhập ngay trong form của phiếu và lưu cùng lúc với phiếu. Bảng con không có mục riêng trên menu. Ai sửa được phiếu thì sửa được các dòng của phiếu.

## Quy tắc khi nhập

Quy tắc chặn dữ liệu sai lúc lưu và báo bằng câu do bạn đặt. Có ba loại:

| Loại | Ví dụ |
|---|---|
| Điều kiện phải đạt | Số người không vượt sức chứa của phòng |
| Không trùng nhau | Mỗi nhân viên chỉ có một đơn trong một ngày |
| Không trùng thời gian | Hai lượt đặt cùng phòng không trùng giờ |

![Quy tắc không cho đặt phòng trùng giờ](../assets/console/builder-rule.png)

Quy tắc và công thức được cơ sở dữ liệu kiểm tra và tính, nên lời gọi API trực tiếp cũng phải tuân theo.

## Vai trò và quyền

Mỗi vai trò là một nhóm người dùng có cùng quyền, ví dụ Quản lý thiết bị và Nhân viên. Ở mục này, đặt tên các vai trò rồi chọn quyền của từng vai trò ở từng bảng:

| Quyền | Ý nghĩa |
|---|---|
| Không được xem | Bảng không hiện trên menu |
| Chỉ xem | Xem mọi dòng |
| Dòng của mình | Thêm dòng mới. Chỉ xem, sửa, xóa được dòng do mình thêm |
| Xem hết, sửa dòng của mình | Xem mọi dòng, thêm dòng mới. Chỉ sửa, xóa được dòng do mình thêm |
| Toàn quyền | Xem, thêm, sửa, xóa mọi dòng |
| Tự chọn | Chọn riêng cho từng việc xem, thêm, sửa, xóa |

Các quyền này được cơ sở dữ liệu kiểm tra, nên lời gọi API trực tiếp cũng phải tuân theo.

## Xem thử

Mục Xem thử mở đúng các màn hình sẽ phát hành, với dữ liệu mẫu. Ô Xem với vai trò cho biết mỗi vai trò thấy gì và làm được gì. Ô bên cạnh đổi sang cỡ màn hình điện thoại.

Dữ liệu ở đây nằm trong trình duyệt. Thêm, sửa, xóa ở đây không ảnh hưởng tới dữ liệu thật.

![Xem thử ứng dụng với dữ liệu mẫu](../assets/console/builder-preview.png)

## Phát hành

Mục Phát hành liệt kê những gì sẽ thay đổi. Khi bản nháp còn chỗ chưa đúng, mục này chỉ ra từng chỗ kèm nút mở đúng nơi cần sửa. Bấm Phát hành, vài giây sau ứng dụng dùng được ở địa chỉ `/apps/<tên ứng dụng>/`.

Sau lần phát hành đầu tiên, console mở trang của ứng dụng. Ở phần Vai trò và người dùng, bấm Thêm người để chọn ai giữ vai trò nào. Người chưa có vai trò thì không dùng được ứng dụng. Thay đổi có hiệu lực sau tối đa 1 phút.

## Sửa ứng dụng đang dùng

Ở trang của ứng dụng, bấm Sửa để mở bản nháp mới từ bản đang dùng. Người dùng vẫn làm việc với bản đang dùng cho tới khi bản nháp được phát hành. Dữ liệu đã nhập luôn được giữ lại:

- Bảng hoặc trường đã xóa chỉ bị ẩn. Nút Dùng lại lấy lại bảng hoặc trường đó cùng dữ liệu cũ.
- Trường bắt buộc thêm vào bảng đã có dữ liệu cần một giá trị mặc định để điền cho các dòng cũ.
- Khi bỏ một lựa chọn, chọn lựa chọn thay thế cho các dòng đang dùng lựa chọn đó.
- Khi đổi công thức, các dòng cũ được tính lại.
- Loại dữ liệu của trường đã phát hành chỉ đổi được từ Chữ ngắn sang Đoạn văn và từ Số nguyên sang Số thập phân.

Mục Phát hành đếm số dòng bị ảnh hưởng, ví dụ số dòng chưa đạt quy tắc mới.

Phần Các bản đã cài đặt ghi mọi bản của ứng dụng. Nút Mở lại thành bản nháp lấy lại các bảng, trường và quyền của một bản cũ. Bản nháp này cần được phát hành thì mới có hiệu lực.

## Khi cần viết thêm mã

Nút Xuất gói tải về file `.zip` chứa [bản khai báo](../apps/manifest.md) của ứng dụng. Lập trình viên giải nén gói này, thêm [file SQL](../apps/database.md), [quy trình](../apps/workflow.md) hoặc [giao diện](../apps/ui.md), rồi cài đặt lại bằng nút Cài đặt từ gói hoặc [bằng lệnh trên máy chủ](../apps/manifest.md#cài-đặt-ứng-dụng). Từ lúc đó, ứng dụng được cập nhật bằng gói và không sửa trên console được nữa.
