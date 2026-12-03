<!-- SPDX-License-Identifier: Apache-2.0 -->
# Lộ trình

Trang này ghi các việc chưa có trong phiên bản hiện tại của lõi và dự kiến làm sau.

- Két bí mật: mật khẩu và khóa của các service được lưu trong OpenBao thay cho file `.env`.
- Chữ ký số: lõi ký số file và kiểm tra chữ ký số, để mọi ứng dụng dùng chung.
- Trộn biểu mẫu: lõi sinh file PDF từ mẫu và dữ liệu, thay cho việc mỗi ứng dụng tự sinh.
- Nạp dữ liệu theo lô từ file hoặc từ hệ thống khác, chạy theo lịch.
- Lớp ngữ nghĩa: các chỉ số và ý nghĩa của dữ liệu được định nghĩa một lần, để các ứng dụng và bảng Grafana dùng chung.
- Giao diện quản trị và thông báo bằng nhiều ngôn ngữ. Hiện realm `saigonos` chỉ có tiếng Việt.
- Trang cổng liệt kê các ứng dụng đã cài đặt. Ứng dụng vừa cài đặt hiện ngay trên trang này.
- Tự phục hồi cấu hình: lõi định kỳ so cấu hình đang chạy với file rồi đặt lại phần bị sửa tay, và lấy cấu hình từ một Git repo.
- Chạy trên Kubernetes và triển khai bằng Argo CD.
- Nhận dữ liệu từ thiết bị IoT qua MQTT.
- Service AI chạy tại chỗ có API kiểu OpenAI, ví dụ Ollama, để ứng dụng dùng AI mà dữ liệu không ra khỏi máy chủ.
