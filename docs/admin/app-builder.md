<!-- SPDX-License-Identifier: Apache-2.0 -->
# Tạo ứng dụng trên console

Quản trị viên tạo được ứng dụng ngay trên [console](console.md) bằng cách chọn và điền, không cần viết code. Ứng dụng tạo theo cách này có cơ sở dữ liệu, quyền theo vai trò, quy trình duyệt, việc tự động, trang chủ có biểu đồ, các màn hình để xem và nhập dữ liệu, mẫu in, API và phần nhập, xuất Excel.

Trang này giải thích từng mục của trang soạn, với ứng dụng quản lý thiết bị làm ví dụ. Để làm theo từng bước từ đầu, xem trang [Tạo ứng dụng nghỉ phép](leave-app.md).

## Bắt đầu

1. Ở trang Ứng dụng của console, bấm Tạo ứng dụng.
2. Đặt tên, ví dụ Quản lý thiết bị. Tên đổi lại được bất cứ lúc nào.
3. Chọn cách bắt đầu rồi bấm Bắt đầu soạn:
   - Trang trắng: tự thêm từng bảng.
   - Mẫu có sẵn: có sẵn bảng, vai trò, quy trình, màn hình và dữ liệu mẫu để xem thử.
   - Sao chép một ứng dụng đang có: lấy bảng, trường, vai trò và quyền. Dữ liệu không được chép.

Trang soạn có chín mục là Thông tin, Dữ liệu, Vai trò và quyền, Quy trình, Tự động hóa, Màn hình, Mẫu in, Xem thử và Phát hành. Mọi thay đổi được tự lưu vào bản nháp. Người dùng của ứng dụng chưa thấy gì cho tới khi bản nháp được phát hành. Hai nút Hoàn tác và Làm lại ở góc trên lấy lại các bước vừa làm. Bản nháp đang soạn nằm ở đầu trang Ứng dụng.

![Mục Dữ liệu của trang soạn](../assets/console/builder-data.png)

Có sáu mẫu, mẫu nào cũng sửa được như ứng dụng tự tạo:

| Mẫu | Nội dung |
|---|---|
| Nghỉ phép | Đơn qua trưởng phòng, trên 3 ngày thì thêm giám đốc duyệt. Lịch nghỉ, số ngày phép còn lại của từng người, đơn và giấy nghỉ phép in ra giấy |
| Đề nghị mua sắm | Đề nghị có nhiều dòng hàng, tổng tiền tự tính. Trên 5 triệu đồng thì cần thêm ba phiếu đồng ý của hội đồng |
| Quản lý thiết bị | Danh sách thiết bị kèm ảnh, phiếu báo hỏng, giao người sửa và chi phí sửa theo tháng |
| Đặt phòng họp | Lịch phòng theo tháng và tuần. Hai lượt đặt cùng phòng không trùng giờ |
| Dự án và công việc | Bảng Kanban, lịch hạn, việc của từng người và tiến độ dự án |
| Văn bản đến và đi | Sổ văn bản đến, trình lãnh đạo, giao phòng và người giải quyết, theo dõi thời hạn. Văn bản đi được cấp số khi đã ký. Phiếu giải quyết theo mẫu của Nghị định 30/2020/NĐ-CP |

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
| Người | Người duyệt, người phụ trách. Chọn một hoặc nhiều người, có thể giới hạn trong một vai trò |
| File đính kèm | Ảnh, hợp đồng, biên bản. Nhận một hoặc nhiều file |
| Liên kết bảng khác | Thiết bị thuộc phòng nào. Chọn một hoặc nhiều dòng của bảng kia |
| Mã tự tăng | Số phiếu như `DN-2026-0001`, được cấp khi lưu hoặc khi tới một trạng thái. Số đếm lại mỗi năm được, kể cả khi mã không ghi năm như số văn bản `15/QĐ-VP` |
| Công thức | Thành tiền, số ngày nghỉ |
| Tính từ bảng khác | Tổng tiền các dòng, số lần mượn |

Bấm vào tên trường để mở phần cài đặt. Mỗi trường đặt được là bắt buộc nhập, không được trùng, có giá trị mặc định và câu gợi ý dưới ô nhập. Kéo biểu tượng sáu chấm để đổi thứ tự trường, hoặc dùng hai nút Chuyển lên và Chuyển xuống. Thứ tự này cũng là thứ tự trên màn hình của ứng dụng.

Trường làm tên của mỗi dòng là chữ hiện ở danh sách và khi bảng khác liên kết tới, ví dụ tên thiết bị.

Phần Tùy chọn khác của mỗi trường có năm cài đặt:

- Bắt đầu một nhóm mới: trường này và các trường sau nằm trong một khung riêng trên form.
- Chỉ hiện khi: trường chỉ hiện khi đạt điều kiện. Ví dụ, Lý do từ chối chỉ hiện khi Trạng thái là Từ chối.
- Chỉ các vai trò sau được nhập và sửa. Ví dụ, chỉ Trưởng phòng đổi được trường Kết quả của đơn nghỉ.
- Chỉ các vai trò sau được xem. Ví dụ, chỉ Kế toán thấy trường Lương. Vai trò khác không thấy trường này ở màn hình, file Excel, mẫu in và lịch sử, cũng không thấy các màn hình cần tới trường này.
- Ô nhập rộng cả dòng của form.

## Tạo bảng từ Excel

Khi đã có danh sách trong file `.xlsx` hoặc `.csv`, bấm Tạo bảng từ Excel rồi chọn file. Mỗi cột thành một trường. Kiểu của trường được đoán theo dữ liệu trong cột, ví dụ cột toàn ngày thành trường Ngày, cột chỉ có vài giá trị lặp lại thành trường Chọn một. Ở bước này, bạn bỏ bớt cột, đổi tên hoặc đổi kiểu của từng trường.

![Chọn cột của file Excel để tạo bảng](../assets/console/builder-excel.png)

Sau khi bấm Tạo bảng, bạn sửa tiếp bảng này như mọi bảng khác. Các dòng của file, tối đa 5.000 dòng, được thêm vào bảng ở lần phát hành đầu tiên của bảng. Mục Phát hành liệt kê các dòng có giá trị sai hoặc trùng. Các dòng này được bỏ qua.

## Công thức và số liệu tự tính

Các ví dụ từ đây dùng mẫu Đề nghị mua sắm. Mỗi đề nghị có nhiều dòng hàng, mỗi dòng hàng chọn một mặt hàng trong danh mục.

Công thức viết bằng tên trường, ví dụ `[Số lượng] * [Đơn giá]`. Bấm tên trường hoặc tên hàm dưới ô công thức để chèn vào chỗ con trỏ. Công thức dùng được cả trường của bảng đang liên kết, ví dụ `[Mặt hàng.Đơn giá]`. Khi công thức sai, dòng chữ đỏ dưới ô cho biết chỗ cần sửa. Trang [Công thức, bảng con và quy tắc](../apps/entity-logic.md#công-thức) ghi mọi phép tính và hàm.

![Soạn công thức bằng tên trường](../assets/console/builder-formula.png)

Trường Tính từ bảng khác đếm hoặc cộng các dòng đang trỏ tới dòng này. Ví dụ, Tổng tiền của một đề nghị là tổng Thành tiền của các dòng hàng. Khi hai bảng không liên kết với nhau, chọn cách tính theo giá trị giống nhau. Ví dụ, mẫu Nghỉ phép cộng số ngày của các đơn có cùng người và cùng năm để ra số ngày đã nghỉ. Người dùng không nhập được các trường tự tính. Hệ thống tính lại mỗi khi dữ liệu thay đổi.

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
| Dòng của đơn vị mình | Thêm dòng mới. Xem, sửa, xóa được dòng do người cùng đơn vị thêm |
| Xem hết, sửa dòng của mình | Xem mọi dòng, thêm dòng mới. Chỉ sửa, xóa được dòng do mình thêm |
| Toàn quyền | Xem, thêm, sửa, xóa mọi dòng |
| Tự chọn | Chọn riêng cho từng việc xem, sửa, xóa, theo các nhóm dòng: mọi dòng, dòng của mình, dòng của người cùng đơn vị, dòng có tên mình ở một trường Người |

Đơn vị của mỗi người được đặt ở trang [Người dùng](console.md#quản-lý-người-dùng) của console. Các quyền này được cơ sở dữ liệu kiểm tra, nên lời gọi API trực tiếp cũng phải tuân theo. File đính kèm có quyền theo dòng: ai xem được dòng thì mở được file của dòng.

Dòng đã xóa được giữ 30 ngày. Người có quyền xóa dòng thì [khôi phục được](../apps/entities.md#xóa-và-khôi-phục) từ đường dẫn ở cuối danh sách.

## Quy trình

Mục Quy trình đặt các bước xử lý cho một bảng, ví dụ đơn nghỉ được gửi, trưởng phòng duyệt, rồi giám đốc duyệt khi nghỉ trên 3 ngày. Chọn bảng ở danh sách bên trái, rồi chọn một trong bốn cách bắt đầu:

| Cách bắt đầu | Các bước có sẵn |
|---|---|
| Duyệt một cấp | Người tạo gửi, một người duyệt, từ chối hoặc trả lại |
| Duyệt hai cấp | Thêm cấp duyệt thứ hai, luôn cần hoặc chỉ khi vượt một mức, ví dụ trên 3 ngày hoặc trên 5 triệu đồng |
| Tiếp nhận và xử lý yêu cầu | Bộ phận tiếp nhận phân công người xử lý, có hạn xử lý |
| Tự đặt các bước | Hai trạng thái đầu và cuối để thêm dần |

Console hỏi ai duyệt ở từng cấp rồi vẽ các bước. Ba mẫu đầu có sẵn các nút Thu hồi, Trả lại, Hủy hoặc Mở lại. Bấm vào một ô hoặc một mũi tên trên hình vẽ để sửa:

- Trạng thái có tên, màu, hạn xử lý và lúc nhắc hạn. Chọn thêm dòng có sửa được ở trạng thái này không, người xử lý có chuyển được cho người khác không và hệ thống làm gì khi quá hạn.
- Hành động là một nút trên trang của dòng. Mỗi hành động có người được bấm, điều kiện, các trường phải điền hoặc hỏi thêm, ý kiến bắt buộc hay không và số người phải cùng đồng ý.

![Soạn quy trình trên hình vẽ](../assets/console/builder-flow.png)

Người tạo dòng không tự duyệt được dòng của mình. Người dùng của ứng dụng có thêm trang Chờ tôi xử lý với số đếm trên menu, ủy quyền được cho người khác khi vắng mặt và nhận thông báo ở chuông. Trang [Quy trình duyệt của thực thể](../apps/entity-workflow.md) mô tả đầy đủ cách hoạt động.

Ngày nghỉ dùng để tính hạn theo ngày làm việc được nhập ở [trang Hệ thống](console.md#lịch-làm-việc).

## Tự động hóa

Mục Tự động hóa đặt các việc mà hệ thống tự làm. Mỗi việc gồm ba phần:

1. Chạy lúc nào: khi thêm dòng, khi một trường đổi, khi tới một trạng thái, khi quá hạn xử lý, trước hoặc sau một ngày ghi ở dòng, hoặc theo lịch.
2. Chỉ chạy với dòng: các điều kiện, ví dụ Tình trạng là Hỏng.
3. Các việc cần làm: gửi thông báo, đổi giá trị trường, thêm dòng vào một bảng, chuyển trạng thái hoặc gọi service bên ngoài.

Nội dung thông báo chèn được giá trị của trường, ví dụ `[Tên] đang hỏng`. Thông báo hiện ở chuông của ứng dụng, và gửi thêm qua email hoặc vào nhóm Telegram khi hệ thống đã có [cấu hình](notifications.md).

![Soạn một việc tự động](../assets/console/builder-automation.png)

### Nhờ AI làm một bước

Việc Gọi service bên ngoài gửi dữ liệu của dòng tới một service, rồi ghi kết quả vào trường. Ví dụ, khi có ý kiến mới, hệ thống nhờ AI tóm tắt ý kiến đó vào trường Tóm tắt:

1. Thêm việc Gọi service bên ngoài rồi bấm Thêm service AI. Địa chỉ soạn sẵn là của OpenRouter. Service khác có API kiểu OpenAI, ví dụ OpenAI hoặc Ollama, cũng dùng được.
2. Nhập tên mô hình và yêu cầu gửi tới AI, ví dụ `Tóm tắt ý kiến sau trong một câu: [Nội dung]`. AI chỉ nhận những gì viết ở ô này.
3. Chọn trường nhận câu trả lời.
4. Phát hành ứng dụng, rồi nhập khóa của service ở trang [Khóa và mật khẩu](keys.md).

![Soạn bước nhờ AI tóm tắt](../assets/console/builder-ai.png)

Nút Thêm service khác dùng cho API bất kỳ trả về JSON, ví dụ tra cứu tên công ty theo mã số thuế. Người dùng không phải chờ service, vì lời gọi chạy sau khi dòng đã được lưu. Mục [Gọi service bên ngoài](../apps/automations.md#gọi-service-bên-ngoài) mô tả cách lấy kết quả và cách thử lại khi lỗi.

Sau khi phát hành, [trang của ứng dụng](console.md#tự-động-hóa-của-ứng-dụng) có nút tắt, bật từng việc và nhật ký các lần chạy. Trang [Tự động hóa](../apps/automations.md) mô tả đầy đủ cách chạy.

## Màn hình

Mục Màn hình đặt cách xem dữ liệu. Danh sách bên trái gồm trang chủ, phần menu, màu, logo và từng bảng.

### Màn hình của bảng

Mỗi bảng có sẵn một danh sách. Thêm màn hình khi cần xem theo cách khác, mỗi màn hình là một thẻ ở đầu trang của bảng:

| Kiểu | Dùng khi |
|---|---|
| Danh sách | Cần chọn cột, lọc, sắp xếp, gom nhóm, có dòng tổng hoặc sửa ngay trong bảng |
| Bảng Kanban | Theo dõi các dòng qua từng trạng thái. Kéo thẻ sang cột khác để chuyển |
| Lịch | Dòng có ngày, ví dụ lịch nghỉ, lịch phòng, hạn nộp. Kéo sang ngày khác để đổi ngày |
| Lưới ảnh | Dòng có ảnh, ví dụ thiết bị, phòng họp |
| Báo cáo | Đếm hoặc cộng theo hai chiều, ví dụ số ngày nghỉ theo đơn vị và theo tháng. Bấm vào một số để mở các dòng tạo ra số đó |

Phần Chỉ hiện các dòng đặt bộ lọc của màn hình. Bộ lọc nhận được nhiều giá trị, ví dụ Trạng thái là Chờ duyệt hoặc Đồng ý, và các khoảng thời gian như hôm nay, tuần này, tháng trước. Chọn thêm vai trò nào thấy màn hình, ví dụ báo cáo chỉ dành cho trưởng phòng. Nút Xem thử màn hình mở ngay màn hình đó với dữ liệu mẫu.

![Soạn một màn hình dạng lịch](../assets/console/builder-screens.png)

Phần Trang chi tiết chia trang của mỗi dòng thành các thẻ, ví dụ Nội dung, Trao đổi và Quá trình.

### Biểu mẫu công khai

Biểu mẫu công khai để người chưa đăng nhập gửi dữ liệu vào một bảng, ví dụ người dân gửi phản ánh. Chọn bảng rồi bấm Mở biểu mẫu, sau đó đặt:

- Tên biểu mẫu, đoạn hướng dẫn và lời cảm ơn.
- Các trường người gửi điền. Trường người, trường liên kết, trường tự tính và trường giới hạn người nhập không dùng được ở đây.
- Các trường xem được bằng mã tra cứu, ví dụ Trạng thái và Trả lời. Mã này hiện ra khi gửi xong.
- Số lần gửi tối đa trong 10 phút từ một địa chỉ mạng.

Bấm Xem thử biểu mẫu để điền thử như người gửi, rồi đổi vai trò để xem cán bộ nhận được gì. Sau khi phát hành, trang của ứng dụng trên console và cuối danh sách của bảng có đường dẫn để gửi cho mọi người. Bấm Đóng biểu mẫu và phát hành lại thì trang ngừng nhận, dữ liệu đã nhận được giữ nguyên. Trang [Biểu mẫu công khai](../apps/public-forms.md) trình bày các giới hạn chống gửi dồn dập.

![Đặt biểu mẫu công khai của bảng Phản ánh](../assets/console/builder-public.png)

### Trang chủ

Trang chủ gồm các khối xếp từ trên xuống:

- Đoạn chữ: lời hướng dẫn cho người dùng.
- Số liệu: một con số, ví dụ số đơn chờ duyệt. Chọn thêm khoảng thời gian thì có dòng so với kỳ trước.
- Biểu đồ: cột, đường hoặc tròn.
- Danh sách ngắn: vài dòng cần chú ý, lấy cột và bộ lọc của một màn hình.

Số liệu được tính theo quyền của người xem. Nhân viên chỉ xem được đơn của mình thì trang chủ cũng chỉ tính các đơn đó.

![Trang chủ của ứng dụng nghỉ phép](../assets/entities/home.png)

### Menu, màu và logo

Menu tự có trang chủ và một mục cho mỗi bảng. Bấm Tự sắp xếp menu để đổi tên, biểu tượng, thứ tự, chia nhóm hoặc thêm từng màn hình vào menu. Màu chính chọn trong sáu màu đã đủ độ tương phản. Logo là ảnh PNG, JPG, WebP hoặc SVG tối đa 200 KB.

## Mẫu in

Mục Mẫu in soạn các văn bản in từ một dòng, ví dụ đơn xin nghỉ hoặc phiếu báo hỏng. Chọn bảng rồi chọn một cách bắt đầu:

| Cách bắt đầu | Nội dung có sẵn |
|---|---|
| Phiếu có sẵn các trường | Phần đầu, tên phiếu, mọi trường của bảng và chữ ký |
| Đơn | Quốc hiệu, tên đơn, kính gửi, nội dung và chữ ký |
| Trang trắng | Tên văn bản |

Văn bản gồm nhiều phần xếp từ trên xuống: phần đầu, tên văn bản, đoạn chữ, bảng dòng con, quá trình xử lý và chữ ký. Trong đoạn chữ, mở Chèn giá trị của trường rồi bấm vào tên trường, ví dụ `Tôi tên là [Người tạo]`. Khi in, tên trường được thay bằng giá trị của dòng. Trường số chèn được dạng viết bằng chữ, ví dụ `[Tổng tiền, bằng chữ]`.

![Soạn mẫu in của đơn nghỉ](../assets/console/builder-print.png)

Trang chi tiết của dòng có nút In. Người dùng in ra giấy A4, lưu thành PDF hoặc tải về file Word. Phông chữ, cỡ chữ, lề và phần đầu theo Phụ lục I của Nghị định 30/2020/NĐ-CP.

## Xem thử

Mục Xem thử mở đúng các màn hình sẽ phát hành, với dữ liệu mẫu. Ô Xem với vai trò cho biết mỗi vai trò thấy gì và làm được gì. Ô bên cạnh chọn một người trong vai trò đó, để thử bước cần nhiều người duyệt hoặc quyền theo đơn vị. Chọn Người chưa đăng nhập để mở biểu mẫu công khai. Quy trình, thông báo và việc tự động đều chạy ở đây, trừ các việc theo ngày và theo lịch. Ô tiếp theo đổi sang cỡ màn hình điện thoại.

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
