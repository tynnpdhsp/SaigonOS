<!-- SPDX-License-Identifier: Apache-2.0 -->
# Ứng dụng

Model của bản khai báo `saigonos-app.json` nằm trong [`saigonos_core/manifest.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/manifest.py) của service `core`. Lệnh của service `apps` nằm trong [`saigonos_core/apps.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/apps.py). Service `apps` chạy với thư mục làm việc `/app` của image và tự ghép tên ứng dụng với thư mục `/apps`. Do đó, file trong thư mục `apps` không nằm trên `sys.path` của Python.

Khi sửa bản khai báo, cần tuân theo các quy tắc sau:

- File [`schemas/saigonos-app.schema.json`](https://github.com/tynnpdhsp/SaigonOS/blob/main/schemas/saigonos-app.schema.json) được sinh từ model bằng lệnh `make schema`. Không sửa tay file này. Kiểm thử `test_schema_file_matches_model` báo lỗi khi file khác với model.
- Trình soạn thảo kiểm tra bản khai báo bằng regex của JavaScript, còn Pydantic dùng regex của Rust. Do đó, mẫu regex không dùng lookahead, lookbehind hay `\d`. Viết `[0-9]` thay cho `\d`, vì `\d` của Rust nhận cả chữ số của các hệ chữ khác.
- Mỗi loại lỗi của Pydantic có thể gặp cần một câu tiếng Việt trong `MESSAGES` hoặc `RULES`. Lỗi chưa có câu riêng được in thành "Giá trị không hợp lệ."
- Khi lõi thêm schema, role của cơ sở dữ liệu, client của Keycloak hoặc route của API Gateway, thêm tên đó vào `RESERVED_NAMES`, với dấu gạch dưới đổi thành dấu gạch ngang. Kiểm thử `test_names_used_by_core_are_reserved` đọc các file SQL, file route và [`setup-realm.lua`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/config/keycloak/setup-realm.lua) để kiểm tra quy tắc này. Danh sách ở trang [Bản khai báo và cài đặt ứng dụng](../apps/manifest.md#bản-khai-báo) cũng phải khớp.
- Lệnh `check` không đi theo symlink và kiểm tra quyền đọc bằng tài khoản chạy service `apps`. Lệnh `saigonos apply --check` truyền tài khoản của người gọi qua tùy chọn `--user` của `docker compose run`. Không chạy service `apps` bằng root.

Khi sửa việc cài đặt ứng dụng, cần tuân theo các quy tắc sau:

- Chỉ hai service `apps` và `installer` có mật khẩu superuser của PostgreSQL, mật khẩu của tài khoản `admin` trong realm master và khóa Admin API của APISIX. Không thêm `POSTGRES_PASSWORD`, `KEYCLOAK_ADMIN_PASSWORD` hay `APISIX_ADMIN_KEY` vào service `core` hay service nhận lời gọi từ bên ngoài. Kiểm thử `test_only_services_that_install_apps_get_admin_secrets` kiểm tra quy tắc này với service `core`.
- File SQL của ứng dụng chạy bằng một kết nối đăng nhập bằng role sở hữu schema của ứng dụng. Không chạy file bằng `SET ROLE` hay `SET SESSION AUTHORIZATION` trong phiên của superuser, vì file có thể dùng `RESET ROLE` hoặc `RESET SESSION AUTHORIZATION` để quay về superuser.
- File SQL chạy qua hàm `core.run_app_sql(script)`, tức lệnh `EXECUTE` bên trong một hàm. Nhờ đó, `COMMIT`, `ROLLBACK` và `SAVEPOINT` trong file bị từ chối. Khi chạy file thẳng bằng giao thức simple query, các câu lệnh trước `COMMIT` được lưu dù file bị lỗi ở sau.
- Hàm `core.record_migration(name, checksum)` ghi file đã chạy vào `core.migrations` trong cùng transaction với file. Hàm lấy `scope` từ `session_user`, nên một ứng dụng chỉ ghi được cho chính nó.
- Lời gọi API vào schema của ứng dụng chạy bằng role `<schema>_user`. Hàm `core.pre_request()` đổi sang role này bằng `SET LOCAL ROLE` sau khi `core.check_token()` kiểm tra `azp`. Role `authenticator` có quyền SET trên role này nhưng không thừa hưởng quyền. Role sở hữu schema thừa hưởng quyền của role này để sửa hàm của nó nhưng không có quyền SET.
- PostgreSQL kiểm tra `SET ROLE` theo `session_user`. Do đó, mọi role mà `authenticator` SET được thì mã chạy trong lời gọi cũng SET được. Sau mỗi file, trong cùng transaction, hàm `core.secure_app()` đổi mọi hàm không khai `SECURITY DEFINER` của ứng dụng thành hàm `SECURITY DEFINER` của role `<schema>_user`, vì PostgreSQL không cho đổi role bên trong hàm như vậy. Chủ của hàm tự có quyền `EXECUTE`, nên hàm `core.secure_app()` thu lại quyền này rồi cấp lại đúng như file đã cấp. Hàm cũng từ chối file cấp quyền trên schema cho role khác `<schema>_user`, `anon` và `workflow`, vì role `<schema>_user` thừa hưởng quyền của `authenticated`.
- Không cấp `set_config` cho role mới. View, chính sách RLS và giá trị mặc định chạy ngoài hàm `SECURITY DEFINER`, nên `set_config('role', ...)` ở đó đổi được role. Service `core` gọi `set_config` bằng role `core_service` trước khi đổi role, rồi trả role về bằng `SET LOCAL ROLE NONE`.
- Event trigger `refuse_runtime_ddl` từ chối lệnh DDL khi `session_user` không phải superuser hay role sở hữu schema của một ứng dụng. Role sở hữu schema chỉ đăng nhập được trong lúc cài đặt. Thiếu event trigger này, mã của ứng dụng lúc phục vụ có thể dùng `ALTER FUNCTION` để đổi hàm về `SECURITY INVOKER`. Do đó, service mới cần tạo bảng hay hàm thì làm bằng migration.
- Chỉ superuser gọi được `core.prepare_app`, `core.open_app_login`, `core.close_app_login` và `core.finish_app`. Kiểm thử `test_functions_for_plugging_apps_are_closed_to_other_roles` kiểm tra quyền của các hàm này.
- Hàm `core.pre_config()` chỉ liệt kê schema còn tồn tại. Khi danh sách có một schema đã bị xóa, PostgREST không nạp được schema cache, và sau khi khởi động lại thì không phục vụ API nào.
- Hàm `core.finish_app` gửi cả `reload config` và `reload schema` tới kênh `pgrst`. PostgREST 16.5 chỉ phục vụ schema mới sau khi nạp lại schema cache, và đọc lại cấu hình mỗi lần nạp như vậy. Do đó, không bỏ `reload schema`.
- Lệnh `saigonos apply` chép ứng dụng vào thư mục `apps/.<tên>.new`, đổi tên bản đang dùng thành `apps/.<tên>.old` rồi mới đặt bản mới vào chỗ. Khi cài đặt lỗi hoặc bị ngắt, bản cũ được trả lại. Lần chạy sau còn thấy `apps/.<tên>.old` thì coi đó là bản đã cài đặt thành công gần nhất. File `apps/.lock` chặn hai lệnh cài đặt chạy cùng lúc, kể cả khi một lệnh do service `installer` chạy. Khi đặt quyền cho file đã chép, bỏ qua symlink, vì `chmod` đổi quyền của file mà symlink trỏ tới.
- Phần Keycloak nằm trong [`saigonos_core/app_keycloak.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/app_keycloak.py). Lệnh `apply` kiểm tra tên client và realm role trên Keycloak trước khi đụng tới cơ sở dữ liệu. Phần tạo và đặt lại client chạy sau các file SQL và trước `core.finish_app`. Nhờ đó, schema của ứng dụng chỉ được đưa vào API khi client đã đúng bản khai báo.
- Client và realm role do SaigonOS tạo mang thuộc tính `saigonos.app` có giá trị là tên ứng dụng. Không nhận một client hay realm role thiếu thuộc tính này, vì `core.pre_request()` cho access token của client trùng tên ứng dụng gọi vào schema của ứng dụng.
- Lệnh `apply` không xóa realm role. Role bị bỏ khỏi bản khai báo chỉ bị bỏ khỏi scope mapping của client, vì xóa role làm mất việc gán role cho người dùng.
- Phần APISIX nằm trong [`saigonos_core/app_gateway.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/app_gateway.py). Route của ứng dụng có mã `app-<tên>` và label `saigonos.app`. Do đó, tên file route của lõi không được bắt đầu bằng `app-`. Kiểm thử `test_route_ids_of_core_never_start_with_prefix_of_apps` kiểm tra quy tắc này. Lệnh `apply` luôn gửi lại toàn bộ route bằng `PUT`, rồi so route APISIX trả về với route đọc được trước đó để biết có thay đổi hay không. APISIX tự thêm giá trị mặc định vào cấu hình của plugin, nên không so route đã lưu với route gửi đi.
- Cấu hình `openid-connect` và `limit-count` của route ứng dụng phải giống route [`api.json`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/config/apisix/routes/api.json). Kiểm thử `test_route_checks_token_and_limits_calls_like_api_route` báo lỗi khi hai bên khác nhau. Plugin `response-rewrite` sửa `basePath` trong tài liệu OpenAPI của ứng dụng, vì `PGRST_OPENAPI_SERVER_PROXY_URI` chỉ có một giá trị cho mọi schema.
- Thiết lập của client nằm trong hàm `wanted_client`. Khi phiên bản Keycloak mới có thêm một loại grant hoặc thiết lập bảo mật cho client, thêm thiết lập đó vào hàm này với giá trị an toàn. Keycloak tự đặt `adminUrl` bằng `rootUrl` cho client mới và gọi tới địa chỉ này khi người dùng đăng xuất, nên hàm đặt `adminUrl` rỗng.

Khi sửa phần quy trình của ứng dụng, cần tuân theo các quy tắc sau:

- Lệnh `check` kiểm tra file BPMN trong [`saigonos_core/bpmn.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/bpmn.py) theo danh sách thẻ và thuộc tính được phép, tức `ELEMENTS` và `EXTENSION_ELEMENTS`, không theo danh sách cấm. Lý do là Operaton chạy mã ở nhiều chỗ, ví dụ `formHandlerClass`, ràng buộc `validator` và listener. Khi service `core` hỗ trợ thêm một thẻ hoặc thuộc tính, thêm vào hai bảng này cùng một kiểm thử.
- Mọi giá trị thuộc tính và nội dung thẻ chứa `${` hoặc `#{` đều qua hàm `expression_problem`, kể cả tên của việc và phần documentation, vì Operaton tính expression ở cả hai chỗ này.
- File BPMN được đọc bằng `xml.parsers.expat` để có số dòng của từng thẻ. Khai báo DOCTYPE bị từ chối, nên file không khai báo được entity.
- Phần Operaton của lệnh `apply` nằm trong [`saigonos_core/app_processes.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/app_processes.py). Mỗi file BPMN là một bản triển khai trong tenant trùng tên ứng dụng, với nguồn `app:<tên>`, bật `enable-duplicate-filtering` và `deploy-changed-only`. Operaton dựa vào tên, nguồn và tenant để bỏ qua file không thay đổi. Do đó, không đổi tên, nguồn hay tenant của bản triển khai.
- Tài khoản `core` thuộc nhóm quản trị của Operaton nên thấy mọi tenant. Service `core` tự lọc theo tenant: `tenantIdIn` hoặc `withoutTenantId` trong truy vấn việc, `GET /process-definition/key/{key}/tenant-id/{tenant}` khi bắt đầu quy trình của ứng dụng. Lời gọi `GET /process-definition/key/{key}` chỉ trả về quy trình không thuộc tenant nào. Service còn so `tenantId` của kết quả với phạm vi của access token, phòng khi Operaton bỏ qua điều kiện lọc.
- Phạm vi của access token nằm trong [`saigonos_core/scopes.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/scopes.py). Claim `azp` trùng tên một ứng dụng trong bảng `core.apps` thì token thuộc ứng dụng đó. Việc và quy trình nằm ngoài phạm vi nhận mã 404 như khi không tồn tại, để token của client khác không biết chúng có hay không.
- Service `core` kiểm tra schema của hàm trước khi chạy bước máy làm: quy trình trong tenant của ứng dụng chỉ gọi hàm trong schema của ứng dụng đó, quy trình không thuộc tenant nào không gọi được hàm của ứng dụng. Lệnh `check` đã kiểm tra quy tắc này, nhưng service có mật khẩu của tài khoản `core` vẫn triển khai được file BPMN mà không qua lệnh `check`.
- Hàm `core.prepare_app` cấp quyền `USAGE` trên schema của ứng dụng cho role `workflow`, để `core.run_step` gọi được hàm của bước máy làm. Hàm này cũng cấp `core.notify`, `core.publish`, `core.send_email` và `core.delete_file` cho role sở hữu schema và role `<schema>_user`.
- Bốn hàm trên lấy ứng dụng đang gọi từ hàm `core.calling_app()`. Hàm này xét `session_user` (file SQL lúc cài đặt), rồi `current_setting('role')` (lời gọi API, PostgREST đặt role này và mã của ứng dụng không đổi được), rồi `azp` trong claims đã niêm phong (service `core` và bước máy làm). Khi claims bị sửa, hàm báo lỗi thay vì coi lời gọi là của hệ thống. Do đó, service `core` đặt `azp` là tên ứng dụng vào claims của bước máy làm trong tenant của ứng dụng.
- Chính sách RLS `recipient_only` của bảng `core.notifications` so cột `app` với `core.calling_app()`. Lời gọi `GET /core/notifications` không tự lọc theo ứng dụng mà dựa vào chính sách này. Khóa chống trùng của `core.notifications` và `core.deliveries` có cả cột `app`.
- Mã của ứng dụng chỉ gửi tin vào kênh `role:<tên>.`, `public:<tên>.` và `user:<tên>.`. Kênh `user:#<sub>` không cần token kênh nên giao diện của mọi ứng dụng nghe được. Do đó, kênh này chỉ mang thông báo không thuộc ứng dụng nào.

Khi sửa việc gỡ ứng dụng, cần tuân theo các quy tắc sau:

- Lệnh `remove` của service `apps` gỡ theo thứ tự route, client, quy trình rồi cơ sở dữ liệu. Mỗi bước bỏ qua phần đã gỡ. Do đó, chạy lại lệnh sau một lần lỗi thì lệnh làm tiếp phần còn lại.
- Hàm `core.remove_app` đặt `applied_at` về `NULL` và ghi `removed_at`. Ở lần cài đặt sau, `apply_database` báo cho `configure_services` rằng ứng dụng vừa bị gỡ, và chỉ khi đó quy trình mới được chạy lại. Không chạy lại quy trình ở mọi lần cài đặt, vì quản trị viên có thể đã tạm dừng một quy trình trong Cockpit.
- Hàm `core.purge_app` xóa dòng của ứng dụng trong `core.deliveries`, `core.notifications`, `core.external_calls`, `core.files`, `core.step_runs` và `core.migrations`, rồi xóa schema và hai role. Khi lõi thêm bảng lưu dữ liệu theo ứng dụng, thêm bảng đó vào hàm này. Không xóa `core.audit_log`.
- Lệnh `apply --all` lấy danh sách ứng dụng từ `core.apps`, không từ thư mục `apps`. Lệnh `saigonos up` chỉ gọi `apply --all` khi thư mục `apps` có ứng dụng, còn `saigonos doctor` kiểm tra từng ứng dụng trong thư mục này. Do đó, lệnh `saigonos remove` xóa cả bản chép của ứng dụng.

Service `core` phục vụ giao diện của ứng dụng bằng [`saigonos_core/ui.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/ui.py). Khi sửa phần này, cần tuân theo các quy tắc sau:

- Ứng dụng đã cài đặt là ứng dụng có `applied_at` trong bảng `core.apps`. Role `core_service` chỉ đọc được các cột `name`, `schema_name`, `title`, `version`, `manifest`, `created_at`, `applied_at` và `removed_at` của bảng này.
- Mỗi phần của đường dẫn phải khớp mẫu `SEGMENT`, nên `.`, `..`, tên bắt đầu bằng dấu chấm, dấu `\` và ký tự điều khiển bị từ chối. Hàm `open_file` mở từng thư mục rồi tới file bằng `O_NOFOLLOW`, mỗi lần mở tính từ thư mục vừa mở. Do đó, không có symlink nào được đi theo, kể cả symlink trỏ vào trong thư mục `ui`. Không thay hàm này bằng `os.path.realpath` hay `StaticFiles`.
- Loại nội dung lấy từ bảng `TYPES` theo phần mở rộng, không lấy từ file `mime.types` của image. Khi giao diện cần một loại file mới, thêm phần mở rộng vào bảng này.

Unit test của phần này nằm trong thư mục [`tests/core`](https://github.com/tynnpdhsp/SaigonOS/tree/main/tests/core) và file [`tests/test_apply.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/tests/test_apply.py). Unit test của phần Keycloak dùng một Keycloak giả trong bộ nhớ, viết theo hành vi đã kiểm tra trên Keycloak 26.8.2. Integration test lấy access token của ứng dụng bằng hàm `Stack.app_token()`, theo luồng Authorization Code với PKCE như trình duyệt. Mỗi kiểm thử cài đặt ứng dụng dùng một tên ứng dụng ngẫu nhiên. Khi stdout không phải terminal, Docker Compose in log build trước kết quả của container, nên kiểm thử chỉ so phần cuối của stdout.

## Service installer

Service `installer` thực hiện các yêu cầu của [console quản trị](../admin/console.md). Vòng lặp của service nằm trong [`saigonos_core/installer.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/installer.py), API của console nằm trong [`saigonos_core/console.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/console.py). Khi sửa hai phần này, cần tuân theo các quy tắc sau:

- Hai service chỉ trao đổi qua các bảng `core.app_packages`, `core.app_package_parts`, `core.app_jobs`, `core.app_job_tokens` và `core.installer_state`. Service `installer` không mở cổng nào.
- Role `core_service` chỉ thêm được yêu cầu, không sửa được trạng thái, thời điểm gửi hay phần đã tải lên của gói. Service `installer` so thời hạn của access token với cột `created_at`, nên cột này phải do cơ sở dữ liệu đặt.
- Mọi yêu cầu đều qua hàm `check_requester` trước khi thực hiện, kể cả yêu cầu chỉ lập kế hoạch. Nhờ đó, service `core` bị chiếm quyền cũng không tự cài đặt được ứng dụng.
- Access token nằm trong bảng riêng không có trigger audit log và bị xóa trước khi yêu cầu được thực hiện. Không thêm cột chứa access token vào bảng `core.app_jobs`.
- Gói được giải nén vào thư mục `apps/.packages/<mã yêu cầu>` rồi mới đặt vào chỗ. Hàm `unpack` từ chối đường dẫn ra ngoài thư mục, liên kết, file trùng tên và gói quá lớn sau khi giải nén.
- Hàm `plan_of` trong [`saigonos_core/plans.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/plans.py) lập kế hoạch mà không thay đổi gì. Khi bản khai báo có mục mới làm thay đổi hệ thống, thêm mục đó vào kế hoạch.
- Service chạy bằng tài khoản sở hữu thư mục làm việc, lấy từ biến `SAIGONOS_OWNER` mà lệnh `saigonos init` ghi vào file `.env`.

## Trang tạo ứng dụng

API của [bản nháp](../admin/app-builder.md) nằm trong [`saigonos_core/drafts.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/drafts.py). Mẫu có sẵn là các file JSON trong thư mục [`saigonos_core/templates`](https://github.com/tynnpdhsp/SaigonOS/tree/main/src/saigonos/stack/core/saigonos_core/templates). Giao diện nằm trong [`web/console`](https://github.com/tynnpdhsp/SaigonOS/tree/main/src/saigonos/stack/core/saigonos_core/web/console). Khi sửa các phần này, cần tuân theo các quy tắc sau:

- Trang soạn chỉ tạo ra bản khai báo `saigonos-app.json`. Tính năng mới được thêm vào model của bản khai báo trước, rồi mới thêm vào trang soạn. Không thêm cách cài đặt nào chỉ dùng được từ console.
- Bản nháp được phát hành qua cùng hàng đợi `core.app_jobs` với gói tải lên, nên vẫn được quét mã độc, lập kế hoạch và kiểm tra access token.
- Hàm `problems_of` kiểm tra bản nháp bằng chính model `Manifest`. Mỗi lỗi kèm đường dẫn tới chỗ sai. Hàm `placeOf` trong [`web/console/js/model/problems.js`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/web/console/js/model/problems.js) đổi đường dẫn này thành mục, bảng và trường.
- Mỗi lần lưu gửi kèm số `revision` vừa nhận. Service `core` từ chối khi số này đã cũ, nên hai người cùng soạn không ghi đè nhau.
- Tên kỹ thuật của bảng, trường và vai trò lấy từ tên tiếng Việt và đổi theo tên cho tới khi được phát hành. Sau đó tên được giữ nguyên, vì tên cột và role đã có dữ liệu. Tên của phần đã bỏ không được dùng lại cho phần mới.
- Phần tính toán nằm trong `web/console/js/model` và không đụng tới DOM, để unit test trong [`tests/web`](https://github.com/tynnpdhsp/SaigonOS/tree/main/tests/web) chạy được bằng Node.js. Giao diện vẽ lại cả mục sau mỗi thay đổi, rồi hàm `morph` chỉ sửa phần DOM khác nhau để con trỏ không bị mất.
- Trang xem thử `/console/xem-thu/` dùng cùng mã với màn hình của ứng dụng, chỉ thay nguồn dữ liệu bằng `memorySource`. Mỗi quy tắc mới của cơ sở dữ liệu cần có trong nguồn này, với cùng mã lỗi của PostgreSQL.
- Bảng `core.app_versions` được ghi bởi trigger của `core.apps` khi bản khai báo thay đổi, nên có cả các bản cài đặt bằng lệnh.

## Mô hình dữ liệu

Mục `entities` của bản khai báo được khai trong [`saigonos_core/entities.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/entities.py). Lệnh DDL được sinh trong [`saigonos_core/model_sql.py`](https://github.com/tynnpdhsp/SaigonOS/blob/main/src/saigonos/stack/core/saigonos_core/model_sql.py). Khi sửa hai phần này, cần tuân theo các quy tắc sau:

- Hàm `model_change` so mô hình mới với mô hình đã lưu trong bảng `core.app_models`, không đọc cấu trúc bảng thật. Hàm chỉ trả về danh sách câu lệnh và lời mô tả, nên kế hoạch và lệnh cài đặt dùng cùng một kết quả.
- Các câu lệnh chạy bằng role sở hữu schema qua `core.run_app_sql`, rồi `core.record_model` ghi mô hình mới trong cùng transaction. Hàm này lấy tên ứng dụng từ `session_user`.
- Không sinh lệnh xóa cột hay xóa bảng. Trường bị bỏ nằm trong `hidden_fields`, thực thể bị bỏ có `hidden` là `true`.
- Tên ràng buộc có dạng `<thực thể>_<trường>_<loại>`, với loại là `text`, `range`, `choice`, `unique` hoặc `ref`. Màn hình đọc tên này từ lỗi của PostgREST để báo lỗi ở đúng ô nhập. Giới hạn 28 và 26 ký tự của hai tên giữ cho tên ràng buộc không dài quá 63 ký tự.
- Trường `text` dùng collation `vi-x-icu` để xếp đúng thứ tự tiếng Việt. Index của trường `unique` dùng collation `C`, nên không phải tạo lại index khi image PostgreSQL có phiên bản ICU mới.
- PostgreSQL 18 không cho đổi biểu thức của cột ảo khi bảng có ràng buộc `CHECK`. Do đó, cột `search_text` được xóa rồi tạo lại. Cột này không lưu dữ liệu.

## Giao diện của lõi

Giao diện do lõi phục vụ nằm trong thư mục [`saigonos_core/web`](https://github.com/tynnpdhsp/SaigonOS/tree/main/src/saigonos/stack/core/saigonos_core/web), gồm `console` cho console quản trị, `model` cho màn hình sinh từ mô hình và `shared` cho phần dùng chung. Giao diện viết bằng JavaScript module và không có bước build. Khi sửa phần này, cần tuân theo các quy tắc sau:

- File được phục vụ tại `/console/assets/` và `/apps/<tên>/assets/` theo đúng cấu trúc thư mục, nên đường dẫn tương đối trong lệnh `import` đúng cả trên ổ cứng lẫn trên trình duyệt. File của `console` không được `import` file của `model` và ngược lại.
- Chính sách `Content-Security-Policy` không cho script, style viết thẳng trong HTML và tài nguyên từ nơi khác. Trang `index.html` của `model` chỉ được thay tên và tiêu đề của ứng dụng, đã đổi các ký tự đặc biệt của HTML.
- Quyền ở màn hình chỉ để ẩn nút. Cơ sở dữ liệu quyết định ai được làm gì.

Kiểm thử `test_web_pages.py` kiểm tra các file này.
