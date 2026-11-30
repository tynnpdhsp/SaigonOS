<!-- SPDX-License-Identifier: Apache-2.0 -->
# OPA

Luật của lõi nằm trong thư mục [`src/saigonos/stack/config/opa`](https://github.com/tynnpdhsp/SaigonOS/tree/main/src/saigonos/stack/config/opa). Unit test của luật nằm trong thư mục [`tests/opa`](https://github.com/tynnpdhsp/SaigonOS/tree/main/tests/opa), mỗi file luật có một file `_test.rego`. Lệnh `make opa-test` chạy `opa fmt`, `opa check --strict` và `opa test` bằng image `openpolicyagent/opa` ghi trong [`compose.yaml`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/compose.yaml). Độ phủ của unit test phải đạt 100%.

- Quyết định cho API Gateway nằm ở tài liệu `decision` trong một package con của `saigonos`, ví dụ `data.saigonos.admin.decision`. File [`system.rego`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/config/opa/system.rego) chỉ cho API của OPA nhận lời gọi `POST` tới các tài liệu này và lời gọi `GET /health`.
- Image của OPA không có shell. Healthcheck dùng lệnh `opa eval` với hàm `http.send` để gọi `/health`. Khi đổi phiên bản OPA, kiểm tra lại healthcheck này và tùy chọn tắt việc kiểm tra phiên bản mới của lệnh `opa run`.
- Plugin `openid-connect` chạy ở pha rewrite, trước plugin `opa` ở pha access. Luật đọc claims bằng `io.jwt.decode` mà không kiểm tra lại chữ ký. Do đó, chỉ đọc claims của access token trên route có plugin `openid-connect` với `bearer_only`.
- Khi không kết nối được OPA, plugin `opa` của APISIX trả mã 403. Khi OPA trả lời không có `result`, plugin trả mã 503. Kiểm thử `test_admin_routes_are_refused_while_opa_is_stopped` kiểm tra cách từ chối này.
- Service `policies` dùng `opa eval` thay cho `opa check` để kiểm tra luật. Lệnh `opa eval` vừa biên dịch mọi file luật vừa kiểm tra `SAIGONOS_ADMIN_NETWORKS` qua tập `config_errors`.
- Luật trong trường `access` của bản khai báo được ghi thành label `saigonos.access.<số thứ tự>` của route `app-<tên>`, mỗi label là JSON không có khoảng trắng. Plugin `opa` của route gửi cả route cho OPA nhờ `with_route`, nên [`apps.rego`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/config/opa/apps.rego) đọc luật từ `input.route.labels`. Label của APISIX dài tối đa 256 ký tự, nên model `AccessRule` từ chối luật dài hơn. Khi đổi phiên bản APISIX, kiểm tra lại giới hạn này.
- Plugin `opa` trên route của ứng dụng có `_meta.priority` là 1000, thấp hơn 1002 của `limit-count`. Do đó, lời gọi bị giới hạn tần suất trước khi tới OPA.
- Label hỏng làm `apps.rego` từ chối mọi lời gọi với mã 503, không bỏ qua luật hỏng.
- Schema của ứng dụng chỉ được phục vụ qua route `app-<tên>`. Route `api` ghi đè header `Accept-Profile` và `Content-Profile` thành `api`. Không thêm route nào khác tới PostgREST, vì lời gọi qua route đó sẽ không qua luật của ứng dụng.
