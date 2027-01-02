# SPDX-License-Identifier: Apache-2.0
import os
import shlex
from datetime import datetime
from ipaddress import IPv6Address, ip_address
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

import click
from click.core import ParameterSource

from saigonos import __version__, compose
from saigonos.apps import (
    NAME,
    AppFolderError,
    app_folders,
    app_name,
    keep_new,
    locked,
    put_in_place,
    remove_copy,
    restore_old,
)
from saigonos.audit import verify as verify_chain
from saigonos.backup import (
    BundleError,
    create_backup,
    drop_key,
    restore_data,
    take_key,
    unpacked,
    version_key,
)
from saigonos.doctor import run_checks
from saigonos.home import (
    APPS_FOLDER,
    BACKUP_FOLDER,
    DEFAULT_ADMIN_PORT,
    DEFAULT_CENTRIFUGO_PORT,
    DEFAULT_HTTP_HOST,
    DEFAULT_HTTP_PORT,
    DEFAULT_KEYCLOAK_PORT,
    DEFAULT_MAX_FILE_SIZE,
    DEFAULT_SEAWEEDFS_PORT,
    LARGEST_FILE_SIZE,
    SettingsError,
    disabled_services,
    init_home,
    parse_env,
    read_env_lines,
    read_url,
)
from saigonos.keys import (
    BEFORE_CORE,
    IN_CORE,
    SERVICE_KEYS,
    forget_keys,
    move_keys,
    move_service_keys,
    new_openbao,
    reset_holders,
    show_key,
)
from saigonos.openbao import KEY_ID, LOST_KEY, UNSEAL_KEY, UnsealKeyError, check_key

PORT = click.IntRange(1, 65535)
DEFAULT_PORTS = {"http": 80, "https": 443}
MARKS = {True: ("BÌNH THƯỜNG", "green"), False: ("LỖI", "red")}
MARK_WIDTH = max(len(label) for label, _ in MARKS.values())
COLUMN_GAP = " " * 4
CHECK_FOLDER = "/check"
START = ("up", "-d", "--wait")
LAKE = (*IN_CORE, "python", "-m", "saigonos_core.lake")

home_option = click.option(
    "--home",
    envvar="SAIGONOS_HOME",
    show_envvar=True,
    type=click.Path(file_okay=False, resolve_path=True, path_type=Path),
    default=lambda: Path.home() / "saigonos",
    help="Thư mục làm việc. Mặc định là ~/saigonos.",
)


def url_host(parts: SplitResult) -> str:
    host = parts.hostname or ""
    return f"[{IPv6Address(host).compressed}]" if parts.netloc.startswith("[") else host


def normalize_url(ctx: click.Context, param: click.Parameter, value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parts = urlsplit(value)
        host = url_host(parts)
        valid = (
            parts.scheme in {"http", "https"}
            and bool(host)
            and parts.port != 0
            and "@" not in parts.netloc
            and parts.path in {"", "/"}
            and not parts.query
            and not parts.fragment
        )
    except ValueError:
        valid = False
    if not valid:
        raise click.BadParameter(
            "địa chỉ phải có dạng http://tên-máy[:cổng] hoặc https://tên-máy[:cổng], "
            "không kèm đường dẫn."
        )
    port = "" if parts.port in {None, DEFAULT_PORTS[parts.scheme]} else f":{parts.port}"
    return f"{parts.scheme}://{host}{port}"


def normalize_host(ctx: click.Context, param: click.Parameter, value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return str(ip_address(value))
    except ValueError:
        raise click.BadParameter(
            "giá trị phải là một địa chỉ IP, ví dụ 127.0.0.1 hoặc 0.0.0.0."
        ) from None


def check_app_name(ctx: click.Context, param: click.Parameter, value: str | None) -> str | None:
    if value is None or value == "" or NAME.fullmatch(value):
        return value
    raise click.BadParameter(
        "tên ứng dụng chỉ gồm chữ thường không dấu, chữ số và dấu gạch ngang, ví dụ kpi."
    )


@click.group(
    help="Quản trị lõi SaigonOS từ dòng lệnh.",
    context_settings={"help_option_names": ["-h", "--help"]},
)
@click.version_option(__version__, prog_name="saigonos", message="%(prog)s %(version)s")
def main() -> None:
    pass


@main.command(
    short_help="Tạo thư mục làm việc và file .env.",
    help=(
        "Tạo thư mục làm việc gồm file compose.yaml, thư mục config và file .env "
        "chứa cấu hình. File khóa mở OpenBao nằm trong thư mục openbao.\n\n"
        "Khi chạy lại, lệnh cập nhật file compose.yaml và thư mục config. "
        "Các giá trị đã có trong file .env được giữ nguyên, trừ những giá trị "
        "được chỉ định lại bằng tùy chọn."
    ),
)
@home_option
@click.option(
    "--url",
    callback=normalize_url,
    help=(
        "Địa chỉ mà người dùng truy cập hệ thống, ví dụ https://dx.example.com. "
        "Mặc định là http://localhost kèm cổng HTTP."
    ),
)
@click.option(
    "--http-host",
    callback=normalize_host,
    help=(
        "Địa chỉ IP mà cổng HTTP của API Gateway lắng nghe. "
        f"Mặc định là {DEFAULT_HTTP_HOST}, chỉ truy cập được từ chính máy cài đặt. "
        "Giá trị 0.0.0.0 cho phép truy cập từ máy khác."
    ),
)
@click.option(
    "--http-port",
    type=PORT,
    help=f"Cổng HTTP của API Gateway trên máy cài đặt. Mặc định là {DEFAULT_HTTP_PORT}.",
)
@click.option(
    "--admin-port",
    type=PORT,
    help=(
        "Cổng quản trị của APISIX, chỉ truy cập được từ chính máy cài đặt. "
        f"Mặc định là {DEFAULT_ADMIN_PORT}."
    ),
)
@click.option(
    "--keycloak-port",
    type=PORT,
    help=(
        "Cổng của Keycloak, chỉ truy cập được từ chính máy cài đặt. "
        "Admin Console của realm master dùng cổng này. "
        f"Mặc định là {DEFAULT_KEYCLOAK_PORT}."
    ),
)
@click.option(
    "--seaweedfs-port",
    type=PORT,
    help=(
        "Cổng Admin UI của SeaweedFS, chỉ truy cập được từ chính máy cài đặt. "
        f"Mặc định là {DEFAULT_SEAWEEDFS_PORT}."
    ),
)
@click.option(
    "--centrifugo-port",
    type=PORT,
    help=(
        "Cổng của API và Admin web của Centrifugo, chỉ truy cập được từ chính máy cài đặt. "
        f"Mặc định là {DEFAULT_CENTRIFUGO_PORT}."
    ),
)
@click.option(
    "--max-file-size",
    type=click.IntRange(1, LARGEST_FILE_SIZE),
    help=(
        f"Dung lượng tối đa của một file tải lên, tính bằng MB, từ 1 đến {LARGEST_FILE_SIZE}. "
        "API Gateway cũng từ chối các lời gọi có nội dung lớn hơn giá trị này. "
        f"Mặc định là {DEFAULT_MAX_FILE_SIZE}."
    ),
)
@click.option(
    "--caddy/--no-caddy",
    default=None,
    help=(
        "Bật hoặc tắt Caddy. Caddy là reverse proxy nhận kết nối HTTPS và tự động lấy "
        "chứng chỉ, dùng khi máy cài đặt chưa có reverse proxy. Mặc định tắt."
    ),
)
@click.option(
    "--monitoring/--no-monitoring",
    default=None,
    help=(
        "Bật hoặc tắt giám sát bằng Prometheus, Loki và Grafana. Grafana có địa chỉ /grafana/ "
        "và chỉ tài khoản quản trị của realm saigonos đăng nhập được. Mặc định tắt."
    ),
)
@click.option(
    "--default-app",
    callback=check_app_name,
    metavar="TÊN",
    help=(
        "Ứng dụng mặc định. Địa chỉ gốc của hệ thống chuyển tới giao diện của ứng dụng này "
        "tại /apps/TÊN/. Giá trị rỗng để tắt. Mặc định tắt."
    ),
)
@click.pass_context
def init(
    ctx: click.Context,
    home: Path,
    url: str | None,
    http_host: str | None,
    http_port: int | None,
    admin_port: int | None,
    keycloak_port: int | None,
    seaweedfs_port: int | None,
    centrifugo_port: int | None,
    max_file_size: int | None,
    caddy: bool | None,
    monitoring: bool | None,
    default_app: str | None,
) -> None:
    try:
        result = init_home(
            home,
            url=url,
            http_host=http_host,
            http_port=http_port,
            admin_port=admin_port,
            keycloak_port=keycloak_port,
            seaweedfs_port=seaweedfs_port,
            centrifugo_port=centrifugo_port,
            max_file_size=max_file_size,
            caddy=caddy,
            monitoring=monitoring,
            default_app=default_app,
        )
    except SettingsError as error:
        raise click.UsageError(str(error)) from error
    except OSError as error:
        raise click.ClickException(f"Không ghi được vào {home}: {error.strerror}") from error
    click.echo(f"Thư mục làm việc: {home}")
    click.echo(f"Địa chỉ truy cập: {result.url}")
    click.echo(f"Địa chỉ lắng nghe: {result.listen}")
    if result.caddy:
        click.echo("Caddy: bật")
    if result.monitoring:
        click.echo("Giám sát: bật")
    if result.default_app:
        click.echo(f"Ứng dụng mặc định: {result.default_app}")
    if result.new_key:
        tell_new_key(home)
    start = "saigonos up"
    if ctx.get_parameter_source("home") is ParameterSource.COMMANDLINE:
        start += f" --home {shlex.quote(str(home))}"
    click.echo(f"Để khởi động, chạy lệnh: {start}")


def tell_new_key(home: Path) -> None:
    click.echo(
        f"Đã tạo file khóa mở OpenBao {home / UNSEAL_KEY}. Hãy giữ riêng một bản của file "
        "này, vì gói sao lưu không có file này."
    )


def run_compose(ctx: click.Context, home: Path, *args: str) -> None:
    try:
        code = compose.run(home, *args)
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error
    if code != 0:
        ctx.exit(code)


def start_services(ctx: click.Context, home: Path) -> None:
    try:
        if compose.run(home, *START) == 0:
            return
        click.echo("Các service chưa khởi động xong. Lệnh đang thử lại một lần.", err=True)
        compose.settle(home)
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error
    run_compose(ctx, home, *START)


def remove_disabled_services(home: Path) -> None:
    services = disabled_services(home)
    if not services:
        return
    try:
        compose.capture(home, "rm", "--stop", "--force", *services)
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error


def waiting() -> None:
    click.echo("Đang chờ một lệnh saigonos khác làm việc với ứng dụng chạy xong.")


@main.command(
    help=(
        "Khởi động các service bằng Docker Compose và chờ đến khi sẵn sàng. "
        "Sau đó, cài đặt lại các ứng dụng đã cài đặt."
    )
)
@home_option
@click.pass_context
def up(ctx: click.Context, home: Path) -> None:
    start(ctx, home)


def keys_to_openbao(home: Path, where: tuple[str, ...]) -> None:
    try:
        moved = move_keys(home, where)
    except (compose.ComposeError, OSError, ValueError) as error:
        click.echo(f"Chưa chuyển được khóa từ file .env vào OpenBao: {error}", err=True)
        return
    if moved.saved:
        click.echo(f"Đã chuyển từ file .env vào OpenBao: {', '.join(moved.saved)}.")
    for problem in moved.problems:
        click.echo(f"Chưa chuyển được từ file .env vào OpenBao {problem}.", err=True)


def service_keys_to_openbao(home: Path) -> None:
    try:
        moved = move_service_keys(home)
    except (compose.ComposeError, OSError) as error:
        raise click.ClickException(
            f"Chưa chuyển được mật khẩu của các service từ file .env vào OpenBao: {error}"
        ) from error
    if moved:
        click.echo(f"Đã chuyển {len(moved)} mật khẩu của các service từ file .env vào OpenBao.")


# Thiếu file khóa thì Docker tự tạo một thư mục trùng tên
def check_home(home: Path) -> None:
    try:
        compose.command(home)
        expected = parse_env(read_env_lines(home)).get(KEY_ID)
        if expected is not None:
            check_key(home / UNSEAL_KEY, expected)
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error
    except UnsealKeyError as error:
        raise click.ClickException(f"{error} {LOST_KEY}") from error


def start(ctx: click.Context, home: Path) -> None:
    check_home(home)
    service_keys_to_openbao(home)
    remove_disabled_services(home)
    # Chuyển khóa trước khi core chạy, để core không coi kênh gửi là chưa cấu hình
    keys_to_openbao(home, BEFORE_CORE)
    start_services(ctx, home)
    click.echo(f"Địa chỉ truy cập: {read_url(home)}")
    if app_folders(home / APPS_FOLDER):
        with locked(home, waiting):
            run_compose(ctx, home, "run", "--rm", "apps", "apply", "--all")


@main.command(help="Dừng và xóa các container. Dữ liệu được giữ lại.")
@home_option
@click.option("--volumes", is_flag=True, help="Xóa cả dữ liệu trong các volume.")
@click.pass_context
def down(ctx: click.Context, home: Path, volumes: bool) -> None:
    remove_disabled_services(home)
    run_compose(ctx, home, "down", *(["--volumes"] if volumes else []))


def install(ctx: click.Context, home: Path, folder: Path) -> None:
    try:
        name = app_name(folder)
    except (OSError, ValueError, AppFolderError) as error:
        raise click.ClickException(f"Không đọc được bản khai báo của ứng dụng: {error}") from error
    apps = home / APPS_FOLDER
    with locked(home, waiting):
        try:
            put_in_place(folder, apps, name)
        except (OSError, ValueError, AppFolderError) as error:
            raise click.ClickException(f"Không chép được ứng dụng vào {apps}: {error}") from error
        try:
            code = compose.run(home, "run", "--rm", "apps", "apply", name)
        except BaseException as error:
            restore_old(apps, name)
            if isinstance(error, compose.ComposeError):
                raise click.ClickException(str(error)) from error
            raise
        if code != 0:
            restore_old(apps, name)
            ctx.exit(code)
        keep_new(apps, name)
    keys_to_openbao(home, IN_CORE)


@main.command(
    short_help="Cài đặt một ứng dụng vào hệ thống.",
    help=(
        "Kiểm tra bản khai báo saigonos-app.json và các thư mục của ứng dụng trong THƯ_MỤC, "
        "chép ứng dụng vào thư mục apps của thư mục làm việc rồi cài đặt ứng dụng "
        "vào hệ thống đang chạy.\n\n"
        "Khi cài đặt lỗi, thư mục apps giữ bản đã cài đặt thành công gần nhất."
    ),
)
@home_option
@click.option(
    "--check",
    is_flag=True,
    help=(
        "Kiểm tra ứng dụng và in kế hoạch cài đặt, không thay đổi hệ thống. "
        "Khi hệ thống chưa chạy, lệnh chỉ kiểm tra ứng dụng."
    ),
)
@click.argument("folder", metavar="THƯ_MỤC", type=click.Path(resolve_path=True, path_type=Path))
@click.pass_context
def apply(ctx: click.Context, home: Path, check: bool, folder: Path) -> None:
    if not folder.exists():
        raise click.ClickException(f"Không tìm thấy thư mục {folder}.")
    if not folder.is_dir():
        raise click.ClickException(f"{folder} không phải thư mục.")
    if ":" in str(folder):
        raise click.ClickException(
            f"Đường dẫn {folder} có dấu hai chấm, "
            "nên Docker Compose không gắn được thư mục này vào container."
        )
    run_compose(
        ctx,
        home,
        "run",
        "--rm",
        "--no-deps",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--volume",
        f"{folder}:{CHECK_FOLDER}:ro",
        "apps",
        "check",
        *(["--plan"] if check else []),
        CHECK_FOLDER,
    )
    if not check:
        install(ctx, home, folder)


@main.command(
    short_help="Gỡ một ứng dụng khỏi hệ thống.",
    help=(
        "Gỡ client, route, giao diện và quy trình của ứng dụng TÊN rồi xóa bản chép của ứng dụng "
        "trong thư mục apps. Schema, dữ liệu, role và việc gán role được giữ lại. "
        "Cài đặt lại ứng dụng thì dùng tiếp dữ liệu cũ."
    ),
)
@home_option
@click.option(
    "--purge",
    is_flag=True,
    help=(
        "Xóa hẳn ứng dụng cùng schema, dữ liệu, file, role và quy trình. "
        "Lệnh hỏi lại trước khi xóa."
    ),
)
@click.option("--yes", is_flag=True, help="Không hỏi lại khi dùng --purge.")
@click.argument("name", metavar="TÊN")
@click.pass_context
def remove(ctx: click.Context, home: Path, purge: bool, yes: bool, name: str) -> None:
    if not NAME.fullmatch(name):
        raise click.ClickException(f"Tên ứng dụng {name} không hợp lệ.")
    try:
        compose.command(home)
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error
    flags = [*(["--purge"] if purge else []), *(["--yes"] if yes else [])]
    with locked(home, waiting):
        run_compose(ctx, home, "run", "--rm", "apps", "remove", name, *flags)
        remove_copy(home / APPS_FOLDER, name)
    if purge:
        try:
            forget_keys(home, name)
        except compose.ComposeError as error:
            raise click.ClickException(
                f"Chưa xóa được khóa của ứng dụng {name} trong OpenBao: {error}"
            ) from error


@main.command(help="Kiểm tra trạng thái các service, API Gateway và các ứng dụng đã cài đặt.")
@home_option
@click.pass_context
def doctor(ctx: click.Context, home: Path) -> None:
    try:
        checks = run_checks(home, read_url(home))
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error
    name_width = max(len(check.name) for check in checks)
    for check in checks:
        label, color = MARKS[check.ok]
        mark = click.style(f"{label:<{MARK_WIDTH}}", fg=color)
        click.echo(COLUMN_GAP.join([mark, f"{check.name:<{name_width}}", check.detail]))
    failed = sum(not check.ok for check in checks)
    if failed:
        click.echo(f"Có {failed} mục lỗi.")
        ctx.exit(1)
    click.echo("Hệ thống hoạt động bình thường.")


@main.command(
    short_help="Tạo gói sao lưu dữ liệu của hệ thống.",
    help=(
        "Tạo gói sao lưu gồm cơ sở dữ liệu, các file trong SeaweedFS, dữ liệu của OpenBao, "
        "file .env, thư mục apps và chứng chỉ của Caddy nếu có. Hệ thống phải đang chạy.\n\n"
        "Trong lúc chép dữ liệu, service openbao và seaweedfs lần lượt tạm dừng. "
        "Gói chứa mật khẩu nên chỉ tài khoản tạo gói đọc được. Gói không có file khóa mở "
        "OpenBao, file này phải được giữ riêng."
    ),
)
@home_option
@click.option(
    "--output",
    type=click.Path(file_okay=False, resolve_path=True, path_type=Path),
    help=f"Thư mục lưu gói. Mặc định là thư mục {BACKUP_FOLDER} trong thư mục làm việc.",
)
def backup(home: Path, output: Path | None) -> None:
    try:
        bundle = create_backup(home, output or home / BACKUP_FOLDER, datetime.now().astimezone())
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error
    except OSError as error:
        raise click.ClickException(f"Không tạo được gói sao lưu: {error}") from error
    size = bundle.stat().st_size / 1024 / 1024
    click.echo(f"Đã tạo gói sao lưu {bundle}, dung lượng {size:.1f} MB.")


@main.command(
    short_help="Khôi phục hệ thống từ một gói sao lưu.",
    help=(
        "Kiểm tra GÓI rồi thay dữ liệu của hệ thống bằng dữ liệu trong gói: cơ sở dữ liệu, "
        "các file trong SeaweedFS, dữ liệu của OpenBao, file .env, thư mục apps và chứng chỉ "
        "của Caddy nếu có. "
        "Sau đó khởi động hệ thống như lệnh saigonos up. Thư mục làm việc chưa có thì "
        "được tạo mới.\n\n"
        "Gói bị sửa dù chỉ một byte, hoặc được tạo bởi phiên bản SaigonOS mới hơn, bị từ chối."
    ),
)
@home_option
@click.option("--yes", is_flag=True, help="Không hỏi lại trước khi thay dữ liệu.")
@click.option(
    "--openbao-key",
    "key_file",
    metavar="FILE",
    type=click.Path(dir_okay=False, resolve_path=True, path_type=Path),
    help=(
        "File khóa mở OpenBao của hệ thống đã tạo gói. Cần có khi khôi phục sang máy khác. "
        "Mặc định dùng file khóa trong thư mục làm việc."
    ),
)
@click.option(
    "--new-openbao-key",
    "new_key",
    is_flag=True,
    help=(
        "Tạo file khóa mới khi đã mất file khóa cũ. Các khóa đã nhập trên console không mở lại "
        "được và phải nhập lại."
    ),
)
@click.argument("bundle", metavar="GÓI", type=click.Path(resolve_path=True, path_type=Path))
@click.pass_context
def restore(
    ctx: click.Context, home: Path, yes: bool, key_file: Path | None, new_key: bool, bundle: Path
) -> None:
    if key_file is not None and new_key:
        raise click.UsageError("Chỉ dùng một trong hai tùy chọn --openbao-key và --new-openbao-key")
    if not bundle.is_file():
        raise click.ClickException(f"Không tìm thấy gói {bundle}.")
    try:
        with unpacked(home, bundle) as (work, manifest):
            if version_key(manifest.version) > version_key(__version__):
                raise click.ClickException(
                    f"Gói được tạo bởi SaigonOS {manifest.version}, mới hơn bản đang cài "
                    f"{__version__}. Hãy cài SaigonOS {manifest.version} trở lên."
                )
            click.echo(f"Gói được tạo lúc {manifest.created} bởi SaigonOS {manifest.version}.")
            if not yes:
                click.confirm(
                    f"Dữ liệu hiện có trong {home} sẽ bị thay bằng dữ liệu của gói. Tiếp tục?",
                    abort=True,
                )
            if new_key:
                drop_key(home, work)
            else:
                take_key(home, work, key_file)
            restore_data(home, work)
    except UnsealKeyError as error:
        raise click.ClickException(
            f"{error} Hãy dùng tùy chọn --openbao-key để chỉ ra file khóa của hệ thống đã tạo gói."
        ) from error
    except BundleError as error:
        raise click.ClickException(f"Không khôi phục được từ gói {bundle}: {error}.") from error
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error
    except SettingsError as error:
        raise click.ClickException(f"File .env trong gói không hợp lệ: {error}") from error
    except OSError as error:
        raise click.ClickException(f"Không khôi phục được từ gói {bundle}: {error}") from error
    start(ctx, home)
    click.echo("Đã khôi phục. Hãy chạy saigonos doctor và saigonos audit verify để kiểm tra.")


@main.group(help="Xem và đổi mật khẩu giữa các service, lưu trong OpenBao.")
def keys() -> None:
    pass


@keys.command("list", help="Liệt kê tên và công dụng của các mật khẩu.")
def keys_list() -> None:
    width = max(map(len, SERVICE_KEYS))
    for name, purpose in SERVICE_KEYS.items():
        click.echo(f"{name:<{width}}{COLUMN_GAP}{purpose}")


@keys.command("show", help="In giá trị của mật khẩu TÊN. OpenBao phải đang chạy.")
@home_option
@click.argument("name", metavar="TÊN", type=click.Choice(list(SERVICE_KEYS)))
def keys_show(home: Path, name: str) -> None:
    try:
        click.echo(show_key(home, name))
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error


@keys.command(
    "rotate",
    short_help="Đổi mật khẩu giữa các service.",
    help=(
        "Đổi các mật khẩu TÊN thành giá trị ngẫu nhiên mới, hoặc mọi mật khẩu khi dùng --all. "
        "Các service dùng mật khẩu đó tự chạy lại, thường dưới một phút. Hệ thống phải đang chạy."
    ),
)
@home_option
@click.option("--all", "every", is_flag=True, help="Đổi mọi mật khẩu.")
@click.option("--yes", is_flag=True, help="Không hỏi lại trước khi đổi.")
@click.argument("names", metavar="[TÊN]...", nargs=-1, type=click.Choice(list(SERVICE_KEYS)))
@click.pass_context
def keys_rotate(
    ctx: click.Context, home: Path, every: bool, yes: bool, names: tuple[str, ...]
) -> None:
    if every == bool(names):
        raise click.UsageError("Hãy ghi tên các mật khẩu cần đổi, hoặc dùng --all")
    if not yes:
        click.confirm("Các service dùng mật khẩu này sẽ chạy lại. Tiếp tục?", abort=True)
    run_compose(ctx, home, "run", "--rm", "apps", "rotate", *names)


@keys.command(
    "reset",
    short_help="Đặt lại mật khẩu của các service theo OpenBao.",
    help=(
        "Khởi động lại hệ thống và đặt lại mật khẩu trong PostgreSQL, Keycloak và Operaton theo "
        "giá trị trong OpenBao. Dùng khi hai nơi khác nhau, ví dụ sau khi đổi mật khẩu của tài "
        "khoản admin ngay trong Keycloak.\n\n"
        "Khi đã mất file khóa mở OpenBao, tùy chọn --new-openbao-key tạo file khóa và kho mới. "
        "Dữ liệu trong cơ sở dữ liệu và kho file được giữ nguyên."
    ),
)
@home_option
@click.option(
    "--new-openbao-key",
    "new_key",
    is_flag=True,
    help=(
        "Tạo file khóa và kho OpenBao mới. Khóa của ứng dụng, cấu hình Telegram và email phải "
        "nhập lại trên console."
    ),
)
@click.option("--yes", is_flag=True, help="Không hỏi lại trước khi đặt lại.")
@click.pass_context
def keys_reset(ctx: click.Context, home: Path, new_key: bool, yes: bool) -> None:
    if not new_key:
        check_home(home)
    if not yes:
        lost = (
            "Khóa của ứng dụng, cấu hình Telegram và email đã nhập trên console sẽ mất. "
            if new_key
            else ""
        )
        click.confirm(f"{lost}Hệ thống dừng vài phút để khởi động lại. Tiếp tục?", abort=True)
    try:
        compose.capture(home, "down")
        if new_key:
            new_openbao(home)
        move_service_keys(home)
        reset_holders(home)
    except (compose.ComposeError, OSError) as error:
        raise click.ClickException(f"Chưa đặt lại được mật khẩu: {error}") from error
    if new_key:
        tell_new_key(home)
    start(ctx, home)


@main.group(help="Làm việc với audit log của cơ sở dữ liệu.")
def audit() -> None:
    pass


@audit.command(
    short_help="Tính lại chuỗi mã băm của audit log.",
    help=(
        "Tính lại chuỗi mã băm của bảng core.audit_log và so sánh với mã băm đã lưu.\n\n"
        "Khi một dòng đã bị sửa hoặc bị xóa, lệnh chỉ ra dòng sai đầu tiên "
        "và kết thúc với mã thoát 1."
    ),
)
@home_option
@click.pass_context
def verify(ctx: click.Context, home: Path) -> None:
    try:
        verdict = verify_chain(home)
    except compose.ComposeError as error:
        raise click.ClickException(str(error)) from error
    click.echo(verdict.detail)
    if not verdict.ok:
        ctx.exit(1)


@main.group(help="Làm việc với hồ dữ liệu của các ứng dụng.")
def lake() -> None:
    pass


@lake.command(
    "run",
    short_help="Chốt số liệu các tháng đã hết rồi chuyển dòng cũ xuống hồ.",
    help=(
        "Chạy ngay việc mà service core làm mỗi giờ: chốt số liệu các tháng đã hết của các mục "
        "snapshots, rồi chuyển dòng cũ hơn hạn của các bảng trong mục archive xuống hồ dữ liệu. "
        "Hệ thống phải đang chạy.\n\n"
        "Khi dữ liệu không đạt luật chất lượng hoặc có lỗi, lệnh kết thúc với mã thoát 1."
    ),
)
@home_option
@click.pass_context
def lake_run(ctx: click.Context, home: Path) -> None:
    run_compose(ctx, home, *LAKE, "run")


@lake.command(
    "query",
    short_help="Chạy câu truy vấn SQL của DuckDB trên hồ dữ liệu.",
    help=(
        "Chạy câu truy vấn SQL của DuckDB trên các file Parquet của hồ dữ liệu. Mỗi bảng trong "
        "mục archive là một view cùng tên, ví dụ nghi_phep.don. Mỗi mục snapshots là một view "
        "trong catalog snapshots, ví dụ snapshots.nghi_phep.chot_don. Bảng lineage chứa phả hệ "
        "của các file.\n\n"
        "Trước khi đọc, lệnh kiểm tra mã băm của từng file. Câu truy vấn không đọc được file "
        "trên máy chủ và không ra được mạng."
    ),
)
@home_option
@click.option("--csv", "as_csv", is_flag=True, help="In kết quả dạng CSV.")
@click.argument("sql", metavar="SQL")
@click.pass_context
def lake_query(ctx: click.Context, home: Path, as_csv: bool, sql: str) -> None:
    run_compose(ctx, home, *LAKE, "query", *(["--csv"] if as_csv else []), "--", sql)


@lake.command(
    "verify",
    short_help="Tính lại mã băm của mọi file trong hồ dữ liệu.",
    help=(
        "Tính lại mã băm của mọi file trong hồ dữ liệu và so với bảng phả hệ core.lineage.\n\n"
        "Khi một file đã bị sửa hoặc bị mất, lệnh chỉ ra file đó và kết thúc với mã thoát 1."
    ),
)
@home_option
@click.pass_context
def lake_verify(ctx: click.Context, home: Path) -> None:
    run_compose(ctx, home, *LAKE, "verify")
