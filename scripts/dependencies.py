# SPDX-License-Identifier: Apache-2.0
import argparse
import difflib
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent
PROJECT_FILE = ROOT / "pyproject.toml"
LOCK_FILE = ROOT / "requirements.txt"
DEV_LOCK_FILE = ROOT / "requirements-dev.txt"
CORE_LOCK_FILE = ROOT / "src" / "saigonos" / "stack" / "core" / "requirements.txt"
STACK_FILE = ROOT / "src" / "saigonos" / "stack" / "compose.yaml"
KEYCLOAK_DOCKERFILE = ROOT / "src" / "saigonos" / "stack" / "keycloak" / "Dockerfile"
DOCKERFILES = (
    ROOT / "src" / "saigonos" / "stack" / "core" / "Dockerfile",
    KEYCLOAK_DOCKERFILE,
)
TABLE_FILE = ROOT / "DEPENDENCIES.md"

ALLOWED_LICENSES = {
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "ISC",
    "MIT",
    "MIT-0",
    "PSF-2.0",
}
DEV_ONLY_LICENSES = {"CC-BY-SA-4.0", "CC0-1.0", "GPL-3.0-or-later"}
IMAGE_LICENSES = {
    "AGPL-3.0-only",
    "Apache-2.0",
    "GPL-2.0-only",
    "MIT",
    "MPL-2.0",
    "PostgreSQL",
    "Python-2.0.1",
}
FONT_LICENSES = {"OFL-1.1"}
VERIFIED_LICENSES = {
    "duckdb": "MIT",
    "h11": "MIT",
    "reuse": "Apache-2.0 AND CC0-1.0 AND CC-BY-SA-4.0 AND GPL-3.0-or-later",
}
DESCRIPTIONS = {
    "asyncpg": "Kết nối service `core` với PostgreSQL",
    "click": "Xây dựng giao diện dòng lệnh cho lệnh `saigonos`",
    "duckdb": "Ghi và đọc file Parquet của hồ dữ liệu",
    "fastapi": "Xây dựng REST API của service `core`",
    "httpx2": "Gọi service `core` trong kiểm thử",
    "packaging": "Đọc và so sánh số phiên bản",
    "pip-licenses": "Đọc giấy phép của các thư viện đã cài đặt",
    "pyjwt": "Kiểm tra chữ ký và thời hạn của access token",
    "pytest": "Chạy kiểm thử",
    "pytest-cov": "Đo coverage khi chạy kiểm thử",
    "reuse": "Kiểm tra thông tin giấy phép của mọi file",
    "ruff": "Kiểm tra lỗi và định dạng mã Python",
    "uv": "Tạo lock file từ `pyproject.toml`",
    "uvicorn": "Chạy service `core` trong container",
}
INDIRECT = "Phụ thuộc gián tiếp"


class Image(NamedTuple):
    license: str
    description: str
    source: str


IMAGES = {
    "apache/apisix:3.19.0-ubuntu": Image(
        "Apache-2.0",
        "Làm API Gateway cho mọi lời gọi từ bên ngoài",
        "https://github.com/apache/apisix/tree/3.19.0",
    ),
    "busybox:1.38.0-musl": Image(
        "GPL-2.0-only",
        "Cung cấp lệnh wget tĩnh cho healthcheck của Loki khi giám sát được bật",
        "https://busybox.net/downloads/busybox-1.38.0.tar.bz2",
    ),
    "caddy:2.11.9-alpine": Image(
        "Apache-2.0",
        "Làm reverse proxy HTTPS và tự động lấy chứng chỉ khi được bật",
        "https://github.com/caddyserver/caddy/tree/v2.11.9",
    ),
    "centrifugo/centrifugo:v6.10.3": Image(
        "Apache-2.0",
        "Gửi cập nhật tức thời tới ứng dụng qua WebSocket",
        "https://github.com/centrifugal/centrifugo/tree/v6.10.3",
    ),
    "chrislusf/seaweedfs:4.54": Image(
        "Apache-2.0",
        "Lưu file của các ứng dụng theo chuẩn S3",
        "https://github.com/seaweedfs/seaweedfs/tree/4.54",
    ),
    "clamav/clamav-debian:1.5.4": Image(
        "GPL-2.0-only",
        "Quét mã độc trong file được tải lên",
        "https://github.com/Cisco-Talos/clamav/tree/clamav-1.5.4",
    ),
    "grafana/alloy:v1.22.0": Image(
        "Apache-2.0",
        "Đọc log của các container và gửi tới Loki khi giám sát được bật",
        "https://github.com/grafana/alloy/tree/v1.22.0",
    ),
    "grafana/grafana:13.3.1": Image(
        "AGPL-3.0-only",
        "Hiển thị bảng theo dõi, metrics và log khi giám sát được bật",
        "https://github.com/grafana/grafana/tree/v13.3.1",
    ),
    "grafana/loki:3.7.10": Image(
        "AGPL-3.0-only",
        "Lưu log của các service khi giám sát được bật",
        "https://github.com/grafana/loki/tree/v3.7.10",
    ),
    "openbao/openbao:2.7.4": Image(
        "MPL-2.0",
        "Lưu khóa của service bên ngoài, token của Telegram và mật khẩu SMTP dưới dạng mã hóa",
        "https://github.com/openbao/openbao/tree/v2.7.4",
    ),
    "openpolicyagent/opa:1.22.4": Image(
        "Apache-2.0",
        "Kiểm tra luật truy cập chung trước khi API Gateway chuyển lời gọi đi",
        "https://github.com/open-policy-agent/opa/tree/v1.22.4",
    ),
    "operaton/operaton:2.2.1": Image(
        "Apache-2.0",
        "Chạy các quy trình BPMN, có Cockpit, Tasklist và Admin",
        "https://github.com/operaton/operaton/tree/v2.2.1",
    ),
    "postgres:18.6-alpine": Image(
        "PostgreSQL",
        "Lưu dữ liệu của Keycloak và của các ứng dụng",
        "https://github.com/postgres/postgres/tree/REL_18_6",
    ),
    "prom/prometheus:v3.16.0": Image(
        "Apache-2.0",
        "Thu và lưu metrics của các service khi giám sát được bật",
        "https://github.com/prometheus/prometheus/tree/v3.16.0",
    ),
    "python:3.14.10-slim-trixie": Image(
        "Python-2.0.1",
        "Làm base image của service `core` và tải font khi build image của Keycloak",
        "https://github.com/python/cpython/tree/v3.14.10",
    ),
    "postgrest/postgrest:v16.5": Image(
        "MIT",
        "Tạo REST API từ cơ sở dữ liệu PostgreSQL",
        "https://github.com/PostgREST/postgrest/tree/v16.5",
    ),
    "quay.io/coreos/etcd:v3.6.16": Image(
        "Apache-2.0",
        "Lưu cấu hình của APISIX",
        "https://github.com/etcd-io/etcd/tree/v3.6.16",
    ),
    "quay.io/keycloak/keycloak:26.8.2": Image(
        "Apache-2.0",
        "Quản lý định danh và đăng nhập một lần",
        "https://github.com/keycloak/keycloak/tree/26.8.2",
    ),
    "wollomatic/socket-proxy:1.13.2": Image(
        "MIT AND Apache-2.0",
        "Cho Alloy và exporter chỉ đọc Docker API khi giám sát được bật",
        "https://github.com/wollomatic/socket-proxy/tree/1.13.2",
    ),
}

PLUGINS = {
    "coraza-proxy-wasm:0.6.0": Image(
        "Apache-2.0",
        "Chặn tấn công web ở API Gateway. File .wasm gồm Coraza 3.3.3 và bộ luật OWASP CRS "
        "4.14.0, cả hai theo giấy phép Apache-2.0",
        "https://github.com/corazawaf/coraza-proxy-wasm/tree/0.6.0",
    ),
}
FONTS = {
    "be-vietnam-pro:5.3.0": Image(
        "OFL-1.1",
        "Font tiếng Việt của trang đăng nhập, trang tài khoản và Admin Console của Keycloak, "
        "lấy từ gói npm `@fontsource/be-vietnam-pro`",
        "https://www.npmjs.com/package/@fontsource/be-vietnam-pro/v/5.3.0",
    ),
}
SPDX_TAG = "SPDX-License-Identifier"
HEADER = f"""\
<!-- {SPDX_TAG}: Apache-2.0 -->
# Thư viện và gói phụ thuộc

File này liệt kê các thư viện, phần mềm và công cụ mà SaigonOS sử dụng. Mỗi dòng ghi phiên bản, \
giấy phép, mô tả và nguồn. File do lệnh `make dependencies` tạo ra từ các lock file, các thư viện \
đã cài đặt và file `compose.yaml`. Không sửa trực tiếp file này.
"""
RUNTIME_SECTION = """
## Thư viện đi kèm sản phẩm

Các thư viện này được cài đặt cùng SaigonOS. Danh sách được lấy từ `requirements.txt`, kể cả \
phụ thuộc gián tiếp.

| Thư viện | Phiên bản | Giấy phép | Mô tả | Nguồn |
|---|---|---|---|---|
"""
CORE_SECTION = """
## Thư viện của service `core`

Các thư viện này được cài đặt vào image của service `core` khi Docker Compose build image trên \
máy cài đặt. Danh sách được lấy từ `src/saigonos/stack/core/requirements.txt`, kể cả phụ thuộc \
gián tiếp. Lock file này ghi mã băm của từng file. Khi cài đặt, pip từ chối file có mã băm khác.

| Thư viện | Phiên bản | Giấy phép | Mô tả | Nguồn |
|---|---|---|---|---|
"""
IMAGE_SECTION = """
## Phần mềm chạy trong container

Các phần mềm này chạy trong container riêng. Danh sách image được lấy từ file \
`src/saigonos/stack/compose.yaml` và dòng `FROM` của hai file \
`src/saigonos/stack/core/Dockerfile`, `src/saigonos/stack/keycloak/Dockerfile`. Image không ghi \
địa chỉ máy chủ được tải từ Docker Hub.

Cột giấy phép ghi giấy phép của phần mềm chính trong image. Giấy phép được kiểm tra tại mã \
nguồn của đúng phiên bản đó. Địa chỉ mã nguồn nằm ở cột nguồn. Hệ điều hành nền và các thư viện \
khác trong image giữ giấy phép riêng.

| Image | Phiên bản | Giấy phép | Mô tả | Nguồn |
|---|---|---|---|---|
"""
PLUGIN_SECTION = """
## Plugin của API Gateway

Plugin này không nằm trong image nào. Service `waf` tải file zip của plugin từ trang Releases \
của dự án, kiểm tra mã băm SHA-256 của file zip và của file `.wasm`, rồi đưa file `.wasm` cho \
APISIX. Phiên bản và hai mã băm được ghi trong service `waf` của file \
`src/saigonos/stack/compose.yaml`.

| Plugin | Phiên bản | Giấy phép | Mô tả | Nguồn |
|---|---|---|---|---|
"""
FONT_SECTION = """
## Font của các trang Keycloak

Font này không nằm trong repo và file release. Khi build image của Keycloak, stage `font` của file \
`src/saigonos/stack/keycloak/Dockerfile` tải gói npm của font, kiểm tra mã băm SHA-256 của gói, \
rồi chép các file woff2 vào theme `saigonos`. Phiên bản và mã băm được ghi trong file Dockerfile \
này. Font Be Vietnam Pro do dự án https://github.com/bettergui/BeVietnamPro thiết kế.

| Font | Phiên bản | Giấy phép | Mô tả | Nguồn |
|---|---|---|---|---|
"""
DEV_SECTION = """
## Công cụ phát triển

Các công cụ này chỉ dùng khi phát triển và khi chạy CI. Chúng không được cài đặt cùng SaigonOS. \
Bảng chỉ liệt kê công cụ khai báo trực tiếp trong `pyproject.toml`. Phụ thuộc gián tiếp của \
chúng nằm trong `requirements-dev.txt`.

| Công cụ | Phiên bản | Giấy phép | Mô tả | Nguồn |
|---|---|---|---|---|
"""


class DependencyError(Exception):
    pass


def normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def vietnamese_list(items: Iterable[str]) -> str:
    ordered = sorted(items)
    if len(ordered) < 2:
        return "".join(ordered)
    return ", ".join(ordered[:-1]) + " và " + ordered[-1]


def footer() -> str:
    return f"""
## Gói đính kèm

- File release `saigonos-X.Y.Z.tar.gz` chỉ chứa mã nguồn của SaigonOS.
- Các thư viện đi kèm sản phẩm được pip tải từ PyPI khi cài đặt.
- Các image ở trên được Docker tải về khi khởi động lần đầu. Trừ image `python` và image của \
Keycloak, SaigonOS dùng nguyên image gốc. Việc cấu hình chỉ thực hiện qua biến môi trường và file \
cấu hình.
- Image `python` là base image của service `core`. Docker Compose build image của service này \
trên máy cài đặt và dùng pip để cài các thư viện của service `core` từ PyPI. File `Dockerfile` ghi \
digest của base image. Lock file ghi mã băm của từng thư viện. Do đó, mọi file được tải về khi \
build đều được đối chiếu mã băm. SaigonOS không phân phối image đã build.
- Image của Keycloak cũng được Docker Compose build trên máy cài đặt, từ image gốc có digest ghi \
trong file `Dockerfile`. Bước build chạy lệnh `kc.sh build` của Keycloak để ghi sẵn các tùy chọn \
build, nên Keycloak không phải build lại mỗi khi container mới khởi động. Sau đó bước build thêm \
theme `saigonos` và font. Theme gồm các file của SaigonOS, kế thừa theme gốc của Keycloak và chỉ \
đổi font. SaigonOS không sửa file nào của Keycloak.
- Plugin của API Gateway được service `waf` tải từ trang Releases của dự án khi khởi động lần \
đầu, rồi được đối chiếu mã băm. SaigonOS dùng nguyên file của dự án và không phân phối lại file \
này.
- Font của các trang Keycloak được tải từ npm khi build image của Keycloak, rồi được đối chiếu mã \
băm. SaigonOS dùng nguyên file của gói và không phân phối lại font.
- SaigonOS không sao chép và không sửa mã nguồn của dự án khác.

## Quy tắc về giấy phép

- Mỗi thư viện và phần mềm giữ nguyên giấy phép gốc.
- Thư viện đi kèm sản phẩm và thư viện của service `core` chỉ được dùng các giấy phép \
{vietnamese_list(ALLOWED_LICENSES)}.
- Phần mềm chạy trong container và plugin của API Gateway chỉ được dùng các giấy phép \
{vietnamese_list(IMAGE_LICENSES)}. Các giấy phép này đều được OSI công nhận.
- Font chỉ được dùng giấy phép {vietnamese_list(FONT_LICENSES)}. Giấy phép này được OSI công nhận.
- Phần mềm theo giấy phép GPL-2.0-only và AGPL-3.0-only chỉ được chạy trong container riêng từ \
image gốc. SaigonOS không sửa mã nguồn của các phần mềm này, chỉ trao đổi với chúng qua kết nối \
mạng và không phân phối lại image. Do đó, các giấy phép này không ảnh hưởng đến giấy phép \
Apache-2.0 của SaigonOS. Mã nguồn của đúng phiên bản đang dùng nằm ở cột nguồn.
- Công cụ phát triển được dùng thêm {vietnamese_list(DEV_ONLY_LICENSES)}. Các công cụ này không \
được phân phối cùng SaigonOS nên không ảnh hưởng đến giấy phép Apache-2.0 của dự án.
- Lệnh `make lint` báo lỗi khi gặp giấy phép khác, gặp image, plugin hoặc font chưa được khai báo \
hoặc gặp base image chưa ghi digest.
"""


def read_lock(path: Path) -> dict[str, str]:
    pins = re.findall(
        r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)", path.read_text(encoding="utf-8"), re.MULTILINE
    )
    return {normalize(name): version for name, version in pins}


def read_declared(project_file: Path) -> tuple[set[str], set[str], set[str]]:
    with project_file.open("rb") as file:
        project = tomllib.load(file)
    groups = project.get("dependency-groups", {})
    runtime, core, dev = (
        {normalize(Requirement(spec).name) for spec in specs}
        for specs in (
            project["project"].get("dependencies", []),
            groups.get("core", []),
            groups.get("dev", []),
        )
    )
    return runtime, core, dev


def read_installed(names: list[str]) -> dict[str, dict[str, str]]:
    if not names:
        return {}
    command = [sys.executable, "-m", "piplicenses", "--format=json", "--with-system"]
    output = subprocess.run(
        [*command, "--packages", *names], check=True, capture_output=True, text=True
    ).stdout
    return {normalize(package["Name"]): package for package in json.loads(output)}


def resolve_license(name: str, reported: str, allowed: set[str]) -> str:
    license_expression = VERIFIED_LICENSES.get(name, reported)
    identifiers = set(re.findall(r"[^\s()]+", license_expression)) - {"AND", "OR", "WITH"}
    if not identifiers or not identifiers <= allowed:
        raise DependencyError(f"Giấy phép ngoài danh sách cho phép: {name} khai báo '{reported}'.")
    return license_expression


def describe(name: str, direct: set[str]) -> str:
    if name not in direct:
        return INDIRECT
    if name not in DESCRIPTIONS:
        raise DependencyError(
            f"{name} chưa có mô tả. Hãy thêm vào DESCRIPTIONS trong scripts/dependencies.py."
        )
    return DESCRIPTIONS[name]


def build_rows(
    pins: dict[str, str],
    direct: set[str],
    installed: dict[str, dict[str, str]],
    allowed: set[str],
) -> str:
    rows = []
    for name, version in sorted(pins.items()):
        found = installed.get(name, {}).get("Version", "chưa cài đặt")
        if found != version:
            raise DependencyError(
                f"{name}: lock file ghi {version} nhưng môi trường có {found}. "
                "Hãy chạy pip install -r requirements-dev.txt."
            )
        license_expression = resolve_license(name, installed[name]["License"], allowed)
        description = describe(name, direct)
        source = f"https://pypi.org/project/{name}/{version}/"
        rows.append(f"| {name} | {version} | {license_expression} | {description} | {source} |\n")
    return "".join(rows)


def read_images(stack_file: Path) -> list[str]:
    text = stack_file.read_text(encoding="utf-8")
    return sorted(set(re.findall(r"^[ \t]+image:[ \t]*(\S+)[ \t]*$", text, re.MULTILINE)))


def read_base_images(dockerfile: Path) -> list[str]:
    text = dockerfile.read_text(encoding="utf-8")
    images = []
    for reference in re.findall(r"^FROM[ \t]+(\S+)", text, re.MULTILINE):
        image, _, digest = reference.partition("@")
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise DependencyError(f"Base image {reference} trong Dockerfile chưa ghi digest.")
        images.append(image)
    return images


def build_image_rows(references: list[str]) -> str:
    rows = []
    for reference in references:
        name, separator, tag = reference.rpartition(":")
        if not separator or "/" in tag or tag == "latest":
            raise DependencyError(f"Image {reference} chưa cố định phiên bản.")
        if reference not in IMAGES:
            raise DependencyError(
                f"Image {reference} chưa được khai báo. Hãy kiểm tra giấy phép của đúng phiên bản "
                "này rồi thêm vào IMAGES trong scripts/dependencies.py."
            )
        image = IMAGES[reference]
        version = re.search(r"\d+(?:\.\d+)*", tag)
        if not version or not re.search(version[0].replace(".", "[._]"), image.source):
            raise DependencyError(
                f"Nguồn của image {reference} không dẫn tới mã nguồn của phiên bản này."
            )
        license_expression = resolve_license(reference, image.license, IMAGE_LICENSES)
        rows.append(
            f"| {name} | {tag} | {license_expression} | {image.description} | {image.source} |\n"
        )
    unused = sorted(IMAGES.keys() - set(references))
    if unused:
        raise DependencyError(
            f"{', '.join(unused)} không còn trong compose.yaml và Dockerfile. "
            "Hãy xóa khỏi IMAGES trong scripts/dependencies.py."
        )
    return "".join(rows)


def read_plugins(stack_file: Path) -> list[str]:
    text = stack_file.read_text(encoding="utf-8")
    versions = re.findall(r'^[ \t]+CORAZA_VERSION:[ \t]*"([^"]+)"[ \t]*$', text, re.MULTILINE)
    return [f"coraza-proxy-wasm:{version}" for version in versions]


def read_fonts(dockerfile: Path) -> list[str]:
    text = dockerfile.read_text(encoding="utf-8")
    versions = re.findall(r"^ARG[ \t]+BE_VIETNAM_PRO_VERSION=(\S+)[ \t]*$", text, re.MULTILINE)
    return [f"be-vietnam-pro:{version}" for version in versions]


def build_download_rows(
    references: list[str],
    declared: dict[str, Image],
    kind: str,
    table: str,
    origin: str,
    licenses: set[str],
) -> str:
    rows = []
    for reference in references:
        name, _, version = reference.rpartition(":")
        if reference not in declared:
            raise DependencyError(
                f"{kind} {name} {version} chưa được khai báo. Hãy kiểm tra giấy phép của đúng "
                f"phiên bản này rồi thêm vào {table} trong scripts/dependencies.py."
            )
        item = declared[reference]
        if version not in item.source:
            raise DependencyError(
                f"Nguồn của {kind.lower()} {name} không dẫn tới mã nguồn của phiên bản {version}."
            )
        license_expression = resolve_license(reference, item.license, licenses)
        rows.append(
            f"| {name} | {version} | {license_expression} | {item.description} | {item.source} |\n"
        )
    unused = sorted(declared.keys() - set(references))
    if unused:
        raise DependencyError(
            f"{', '.join(unused)} không còn trong {origin}. "
            f"Hãy xóa khỏi {table} trong scripts/dependencies.py."
        )
    return "".join(rows)


def build_plugin_rows(references: list[str]) -> str:
    return build_download_rows(
        references, PLUGINS, "Plugin", "PLUGINS", "compose.yaml", IMAGE_LICENSES
    )


def build_font_rows(references: list[str]) -> str:
    return build_download_rows(
        references, FONTS, "Font", "FONTS", "Dockerfile của Keycloak", FONT_LICENSES
    )


def build_table(
    lock_file: Path = LOCK_FILE,
    dev_lock_file: Path = DEV_LOCK_FILE,
    project_file: Path = PROJECT_FILE,
    stack_file: Path = STACK_FILE,
    core_lock_file: Path = CORE_LOCK_FILE,
    dockerfiles: tuple[Path, ...] = DOCKERFILES,
    font_file: Path = KEYCLOAK_DOCKERFILE,
) -> str:
    runtime, core, dev = read_declared(project_file)
    locked = read_lock(lock_file)
    core_locked = read_lock(core_lock_file)
    dev_locked = read_lock(dev_lock_file)
    missing = sorted(dev - dev_locked.keys())
    if missing:
        raise DependencyError(
            f"{', '.join(missing)} chưa có trong requirements-dev.txt. Hãy chạy make lock."
        )
    dev_pins = {name: dev_locked[name] for name in dev}
    installed = read_installed(sorted(locked.keys() | core_locked.keys() | dev_pins.keys()))
    return (
        HEADER
        + RUNTIME_SECTION
        + build_rows(locked, runtime, installed, ALLOWED_LICENSES)
        + CORE_SECTION
        + build_rows(core_locked, core, installed, ALLOWED_LICENSES)
        + IMAGE_SECTION
        + build_image_rows(
            sorted(
                {
                    *read_images(stack_file),
                    *(image for file in dockerfiles for image in read_base_images(file)),
                }
            )
        )
        + PLUGIN_SECTION
        + build_plugin_rows(read_plugins(stack_file))
        + FONT_SECTION
        + build_font_rows(read_fonts(font_file))
        + DEV_SECTION
        + build_rows(dev_pins, dev, installed, ALLOWED_LICENSES | DEV_ONLY_LICENSES)
        + footer()
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Tạo DEPENDENCIES.md từ các lock file và file compose.yaml."
    )
    parser.add_argument("--check", action="store_true", help="chỉ so sánh, không ghi file")
    arguments = parser.parse_args(argv)
    try:
        table = build_table()
    except DependencyError as error:
        print(error, file=sys.stderr)
        return 1
    if not arguments.check:
        TABLE_FILE.write_text(table, encoding="utf-8")
        return 0
    current = TABLE_FILE.read_text(encoding="utf-8") if TABLE_FILE.exists() else ""
    if current == table:
        return 0
    sys.stderr.writelines(
        difflib.unified_diff(
            current.splitlines(keepends=True),
            table.splitlines(keepends=True),
            "DEPENDENCIES.md",
            "bảng tạo lại",
        )
    )
    print(
        "DEPENDENCIES.md không khớp với lock file hoặc file compose.yaml. "
        "Hãy chạy make dependencies.",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
