# SPDX-License-Identifier: Apache-2.0
import json
import os
from fnmatch import fnmatchcase
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network
from itertools import combinations
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal, NamedTuple
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    TypeAdapter,
    ValidationError,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    field_validator,
    model_validator,
)
from pydantic.json_schema import GenerateJsonSchema
from pydantic_core import InitErrorDetails, PydanticCustomError, core_schema

from saigonos_core.automation_checks import service_flaws
from saigonos_core.bpmn import Finding, check_processes
from saigonos_core.entities import (
    ENTITIES,
    ENTITY_ERRORS,
    ENTITY_LITERALS,
    ENTITY_RULES,
    Entity,
)
from saigonos_core.entity_checks import entity_errors, home_errors, menu_errors
from saigonos_core.patterns import (
    NAME_PATTERN,
    SQL_NAME_PATTERN,
    TEXT_PATTERN,
    TITLE_LENGTH,
    RoleName,
)
from saigonos_core.screen_rules import (
    COLOR_LITERAL,
    HOME_LITERALS,
    HOME_RULES,
    MENU_LITERALS,
    MENU_RULES,
)
from saigonos_core.screens import BLOCKS, COLORS, MENU, AppColor, Block, MenuItem
from saigonos_core.starting import starts_in

MANIFEST = "saigonos-app.json"
DIALECT = "https://json-schema.org/draft/2020-12/schema"
NAME_LENGTH = 32
DESCRIPTION_LENGTH = 255
VERSION_LENGTH = 64
FOLDER_LENGTH = 255
RESERVED_PREFIX = "pg-"
RESERVED_NAMES = frozenset(
    {
        "account",
        "account-console",
        "admin-cli",
        "anon",
        "api",
        "apps",
        "auth",
        "auth-admin",
        "authenticated",
        "authenticator",
        "broker",
        "centrifugo",
        "console",
        "core",
        "core-service",
        "default-app",
        "grafana",
        "information-schema",
        "keycloak",
        "lake",
        "main",
        "memory",
        "operaton",
        "portal",
        "postgres",
        "public",
        "realm-management",
        "realtime",
        "saigonos",
        "security-admin-console",
        "snapshots",
        "system",
        "temp",
        "workflow",
    }
)
NUMBER = "(?:0|[1-9][0-9]*)"
IDENTIFIER = f"(?:{NUMBER}|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
VERSION_PATTERN = (
    rf"^{NUMBER}\.{NUMBER}\.{NUMBER}"
    rf"(?:-{IDENTIFIER}(?:\.{IDENTIFIER})*)?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)
ACCESS_PATH_PATTERN = r"^/[A-Za-z0-9_.*/-]*$"
ACCESS_PATH_LENGTH = 200
ACCESS_RULES = 20
LABEL_LENGTH = 256
TABLE_LENGTH = 47
COLUMN_LENGTH = 63
SEARCH_TABLES = 20
SEARCH_COLUMNS = 10
RELATION_LENGTH = 63
ARCHIVE_TABLES = 20
SNAPSHOTS = 20
QUALITY_RULES = 20
RULE_COLUMNS = 10
KEEP_DAYS = 36500
RULE_KINDS = ("not_null", "unique", "range")
SERVICES = 10
SERVICE_CALLS = 20
URL_PATTERN = r"^https?://\S+$"
URL_LENGTH = 255
KEY_PATTERN = "^[A-Z][A-Z0-9_]*$"
KEY_LENGTH = 64
RESERVED_KEY_PREFIXES = (
    "APISIX_",
    "CADDY_",
    "CENTRIFUGO_",
    "COMPOSE_",
    "CORE_",
    "GRAFANA_",
    "KEYCLOAK_",
    "OPENBAO_",
    "OPERATON_",
    "POSTGREST_",
    "POSTGRES_",
    "SAIGONOS_",
    "SEAWEEDFS_",
    "SMTP_",
    "TELEGRAM_",
)
HEADER_PATTERN = "^[A-Za-z0-9-]+$"
HEADER_LENGTH = 64
FORBIDDEN_HEADERS = frozenset(
    {
        "accept-encoding",
        "connection",
        "content-length",
        "content-type",
        "cookie",
        "host",
        "keep-alive",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)
PLAIN_HTTP = (
    "Địa chỉ dùng http nên khóa được gửi đi mà không được mã hóa. "
    "Chỉ nên dùng http trong mạng nội bộ tin cậy."
)
PREFIX_PATTERN = "^(?:[!-~]+ ?)?$"
PREFIX_LENGTH = 32
CALLS_PER_MINUTE = 20
MOST_CALLS_PER_MINUTE = 600
SEGMENT = "[A-Za-z0-9_-][A-Za-z0-9_.-]*"
FOLDER_PATTERN = f"^{SEGMENT}(?:/{SEGMENT})*/?$"
LOGO_PATTERN = f"^{SEGMENT}(?:/{SEGMENT})*\\.(?:png|jpg|jpeg|webp|svg)$"
LOGO_SIZE = 200 * 1024
REQUIRED_FILES = {
    "database": ("*.sql", "không có file .sql nào"),
    "processes": ("*.bpmn", "không có file .bpmn nào"),
    "ui": ("index.html", "không có file index.html"),
    "data": ("*.json", "không có file .json nào"),
}
WRITTEN = ("database", "processes", "ui")
TEXT_RULE = (
    "Giá trị không được để trống, không có khoảng trắng ở đầu hoặc cuối "
    "và không chứa ký tự điều khiển."
)
TABLE_RULE = (
    "Tên bảng gồm chữ thường không dấu, chữ số và dấu gạch dưới, bắt đầu bằng chữ cái "
    "hoặc dấu gạch dưới. Ví dụ: don_nghi."
)
COLUMN_RULE = (
    "Tên cột gồm chữ thường không dấu, chữ số và dấu gạch dưới, bắt đầu bằng chữ cái "
    "hoặc dấu gạch dưới. Ví dụ: ly_do."
)
FOLDER_RULE = (
    "Đường dẫn tính từ thư mục ứng dụng, ví dụ ui hoặc web/dist. "
    "Mỗi cấp gồm chữ cái không dấu, chữ số, dấu chấm, dấu gạch ngang, dấu gạch dưới "
    "và không bắt đầu bằng dấu chấm."
)
WRONG_SHAPE = "Giá trị không đúng dạng."
RULES = {
    ("name",): (
        "Tên ứng dụng gồm các cụm chữ thường không dấu và chữ số, nối với nhau bằng "
        "một dấu gạch ngang. Tên bắt đầu bằng chữ cái. Ví dụ: nghi-phep."
    ),
    ("title",): TEXT_RULE,
    ("version",): "Phiên bản phải theo Semantic Versioning, ví dụ 1.0.0 hoặc 1.0.0-beta.1.",
    ("roles", "name"): (
        "Tên role có dạng <tên ứng dụng>.<vai trò>. Vai trò viết theo quy tắc của "
        "tên ứng dụng. Ví dụ: nghi-phep.quan-ly."
    ),
    ("roles", "description"): TEXT_RULE,
    ("database",): FOLDER_RULE,
    ("processes",): FOLDER_RULE,
    ("ui",): FOLDER_RULE,
    ("data",): FOLDER_RULE,
    ("access", "paths"): (
        "Đường dẫn bắt đầu bằng dấu /, tính từ /apps/<tên ứng dụng>/api. Đường dẫn gồm "
        "chữ cái không dấu, chữ số, dấu chấm, dấu gạch ngang, dấu gạch dưới, dấu / và dấu *. "
        "Ví dụ: /rpc/duyet_don hoặc /don*."
    ),
    ("access", "roles"): (
        "Tên role có dạng <tên ứng dụng>.<vai trò>. Vai trò viết theo quy tắc của "
        "tên ứng dụng. Ví dụ: nghi-phep.quan-ly."
    ),
    ("search", "table"): TABLE_RULE,
    ("search", "columns"): COLUMN_RULE,
    ("archive", "table"): TABLE_RULE,
    ("archive", "column"): COLUMN_RULE,
    ("archive", "rules", "columns"): COLUMN_RULE,
    ("archive", "rules", "column"): COLUMN_RULE,
    ("snapshots", "view"): (
        "Tên view hoặc bảng gồm chữ thường không dấu, chữ số và dấu gạch dưới, bắt đầu bằng "
        "chữ cái hoặc dấu gạch dưới. Ví dụ: chot_don."
    ),
    ("snapshots", "column"): COLUMN_RULE,
    ("snapshots", "rules", "columns"): COLUMN_RULE,
    ("snapshots", "rules", "column"): COLUMN_RULE,
    ("services", "name"): (
        "Tên service gồm các cụm chữ thường không dấu và chữ số, nối với nhau bằng một "
        "dấu gạch ngang. Tên bắt đầu bằng chữ cái. Ví dụ: openrouter."
    ),
    ("services", "url"): (
        "Địa chỉ bắt đầu bằng https:// hoặc http:// và không chứa khoảng trắng. "
        "Ví dụ: https://api.example.com/v1."
    ),
    ("services", "key"): (
        "Tên khóa gồm chữ hoa không dấu, chữ số và dấu gạch dưới, bắt đầu bằng chữ cái. "
        "Ví dụ: NGHI_PHEP_API_KEY."
    ),
    ("services", "header"): (
        "Tên header gồm chữ cái không dấu, chữ số và dấu gạch ngang. "
        "Ví dụ: Authorization hoặc X-Api-Key."
    ),
    ("services", "prefix"): (
        "Tiền tố gồm các ký tự ASCII nhìn thấy được và có thể kết thúc bằng một dấu cách. "
        'Ví dụ: "Bearer ".'
    ),
    ("services", "calls", "path"): (
        "Đường dẫn bắt đầu bằng dấu /, tính từ địa chỉ của service. Đường dẫn gồm chữ cái "
        "không dấu, chữ số, dấu chấm, dấu gạch ngang, dấu gạch dưới, dấu / và dấu *. "
        "Ví dụ: /chat/completions hoặc /models/**."
    ),
    ("logo",): (
        "Logo là một file .png, .jpg, .webp hoặc .svg trong thư mục ứng dụng. Ví dụ: logo.png."
    ),
    **{("home", *place): rule for place, rule in HOME_RULES.items()},
    **{("menu", *place): rule for place, rule in MENU_RULES.items()},
    **ENTITY_RULES,
}
LITERALS = {
    ("color",): COLOR_LITERAL,
    **{("home", *place): text for place, text in HOME_LITERALS.items()},
    **{("menu", *place): text for place, text in MENU_LITERALS.items()},
    **ENTITY_LITERALS,
}
MESSAGES = {
    "missing": "Thiếu trường bắt buộc.",
    "extra_forbidden": "Không có trường này. Hãy kiểm tra lỗi chính tả.",
    "string_type": "Giá trị phải là một chuỗi.",
    "list_type": "Giá trị phải là một danh sách.",
    "model_type": "Giá trị phải là một đối tượng JSON.",
    "too_short": "Danh sách phải có ít nhất {min_length} phần tử.",
    "string_too_long": "Giá trị dài tối đa {max_length} ký tự.",
    "too_long": "Danh sách có tối đa {max_length} phần tử.",
    "bool_type": "Giá trị phải là true hoặc false.",
    "literal_error": "Phương thức phải là GET, POST, PATCH, PUT hoặc DELETE.",
    "int_type": "Giá trị phải là một số nguyên.",
    "float_type": "Giá trị phải là một số.",
    "finite_number": "Giá trị phải là một số hữu hạn.",
    "greater_than_equal": "Giá trị phải lớn hơn hoặc bằng {ge}.",
    "less_than_equal": "Giá trị phải nhỏ hơn hoặc bằng {le}.",
    "model_attributes_type": "Giá trị phải là một đối tượng JSON.",
    "union_tag_invalid": "Luật phải là not_null, unique hoặc range.",
    "union_tag_not_found": "Thiếu trường rule. Luật phải là not_null, unique hoặc range.",
}
DUPLICATE_TABLE = 'Bảng "{table}" được khai báo hai lần.'
CUSTOM_ERRORS = {
    "reserved_prefix",
    "reserved_name",
    "role_prefix",
    "duplicate_role",
    "network",
    "access_condition",
    "access_length",
    "access_role",
    "duplicate_table",
    "duplicate_column",
    "duplicate_view",
    "range_bound",
    "range_order",
    "service_url",
    "service_header",
    "duplicate_service",
    "duplicate_call",
    "key_prefix",
    "key_reserved",
    *ENTITY_ERRORS,
}
JSON_MESSAGES = {
    "Expecting value": "thiếu giá trị",
    "Expecting ',' delimiter": "thiếu dấu phẩy",
    "Expecting ':' delimiter": "thiếu dấu hai chấm",
    "Expecting property name enclosed in double quotes": "tên trường phải nằm trong dấu nháy kép",
    "Unterminated string starting at": "chuỗi thiếu dấu nháy kép đóng",
    "Invalid control character at": "chuỗi chứa ký tự điều khiển",
    "Extra data": "có nội dung thừa sau đối tượng JSON",
    "Illegal trailing comma before end of object": "thừa dấu phẩy trước dấu }",
    "Illegal trailing comma before end of array": "thừa dấu phẩy trước dấu ]",
}

Folder = Annotated[str, Field(pattern=FOLDER_PATTERN, max_length=FOLDER_LENGTH)]
Logo = Annotated[str, Field(pattern=LOGO_PATTERN, max_length=FOLDER_LENGTH)]
AccessPath = Annotated[str, Field(pattern=ACCESS_PATH_PATTERN, max_length=ACCESS_PATH_LENGTH)]
Method = Literal["GET", "POST", "PATCH", "PUT", "DELETE"]
ColumnName = Annotated[str, Field(pattern=SQL_NAME_PATTERN, max_length=COLUMN_LENGTH)]


class Role(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: RoleName = Field(
        description="Tên realm role, có dạng <tên ứng dụng>.<vai trò>. Ví dụ: nghi-phep.quan-ly."
    )
    description: str = Field(
        pattern=TEXT_PATTERN, max_length=DESCRIPTION_LENGTH, description="Mô tả của role."
    )


class AccessRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    methods: list[Method] | None = Field(
        None,
        min_length=1,
        description=(
            "Các phương thức HTTP mà luật áp dụng. GET áp dụng cả cho HEAD. "
            "Khi không khai, luật áp dụng cho mọi phương thức."
        ),
    )
    paths: list[AccessPath] | None = Field(
        None,
        min_length=1,
        description=(
            "Các đường dẫn mà luật áp dụng, tính từ /apps/<tên ứng dụng>/api, theo cú pháp glob. "
            "Dấu * khớp với một cấp, dấu ** khớp với nhiều cấp. "
            "Khi không khai, luật áp dụng cho mọi đường dẫn."
        ),
    )
    roles: list[RoleName] | None = Field(
        None,
        min_length=1,
        description="Người gọi phải có ít nhất một trong các role này của ứng dụng.",
    )
    networks: list[str] | None = Field(
        None,
        min_length=1,
        description=(
            "Địa chỉ IP của người gọi phải thuộc một trong các dải mạng này, "
            "viết theo dạng CIDR. Ví dụ: 192.168.1.0/24."
        ),
    )
    otp: StrictBool = Field(False, description="Người gọi phải đăng nhập bằng mật khẩu và mã OTP.")

    @field_validator("networks")
    @classmethod
    def networks_are_cidr(cls, networks: list[str] | None) -> list[str] | None:
        for network in networks or []:
            try:
                valid_network = "/" in network and ip_network(network, strict=True)
            except ValueError:
                valid_network = False
            if not valid_network:
                raise PydanticCustomError(
                    "network",
                    'Dải mạng "{network}" không hợp lệ. Hãy viết theo dạng CIDR, '
                    "ví dụ 192.168.1.0/24.",
                    {"network": network},
                )
        return networks

    @model_validator(mode="after")
    def has_condition(self) -> "AccessRule":
        if not (self.roles or self.networks or self.otp):
            raise PydanticCustomError(
                "access_condition", "Luật phải có ít nhất một điều kiện roles, networks hoặc otp."
            )
        if len(self.label()) > LABEL_LENGTH:
            raise PydanticCustomError(
                "access_length",
                "Luật dài {length} ký tự khi ghi vào route của APISIX, tối đa {limit} ký tự. "
                "Hãy tách thành nhiều luật.",
                {"length": len(self.label()), "limit": LABEL_LENGTH},
            )
        return self

    def label(self) -> str:
        return json.dumps(self.model_dump(exclude_defaults=True), separators=(",", ":"))


class SearchTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: str = Field(
        pattern=SQL_NAME_PATTERN,
        max_length=TABLE_LENGTH,
        description="Tên bảng trong schema của ứng dụng. Ví dụ: don_nghi.",
    )
    columns: list[ColumnName] = Field(
        min_length=1,
        max_length=SEARCH_COLUMNS,
        description="Các cột cần tìm. Mỗi cột có kiểu text, varchar hoặc char.",
    )

    @field_validator("columns")
    @classmethod
    def columns_are_unique(cls, columns: list[str]) -> list[str]:
        return unique_columns(columns)


def unique_columns(columns: list[str]) -> list[str]:
    for index, column in enumerate(columns):
        if column in columns[:index]:
            raise PydanticCustomError(
                "duplicate_column", 'Cột "{column}" được khai báo hai lần.', {"column": column}
            )
    return columns


RelationName = Annotated[str, Field(pattern=SQL_NAME_PATTERN, max_length=RELATION_LENGTH)]
RuleColumns = Annotated[
    list[ColumnName],
    Field(min_length=1, max_length=RULE_COLUMNS),
    AfterValidator(unique_columns),
]
Bound = Annotated[float, Field(strict=True, allow_inf_nan=False)]
KeepDays = Annotated[int, Field(strict=True, ge=1, le=KEEP_DAYS)]
TIME_COLUMN = "Cột thời gian của dòng, có kiểu timestamptz, timestamp hoặc date."


class NotNullRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: Literal["not_null"] = Field(description="Các cột phải có giá trị ở mọi dòng.")
    columns: RuleColumns = Field(description="Các cột không được có giá trị NULL.")


class UniqueRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: Literal["unique"] = Field(description="Không có hai dòng trùng mã.")
    columns: RuleColumns = Field(
        description=(
            "Các cột tạo thành mã. Hai dòng không được trùng giá trị ở mọi cột này. "
            "Dòng có cột rỗng không được tính."
        )
    )


class RangeRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: Literal["range"] = Field(description="Giá trị của cột phải nằm trong khoảng.")
    column: ColumnName = Field(
        description="Cột kiểu số cần kiểm. Dòng có cột rỗng không bị tính là vi phạm."
    )
    min: Bound | None = Field(None, description="Giá trị nhỏ nhất được phép.")
    max: Bound | None = Field(None, description="Giá trị lớn nhất được phép.")

    @model_validator(mode="after")
    def has_bounds(self) -> "RangeRule":
        if self.min is None and self.max is None:
            raise PydanticCustomError(
                "range_bound", "Luật range phải có ít nhất một trong hai giá trị min và max."
            )
        if self.min is not None and self.max is not None and self.min > self.max:
            raise PydanticCustomError("range_order", "Giá trị min phải nhỏ hơn hoặc bằng max.")
        return self


QualityRule = Annotated[NotNullRule | UniqueRule | RangeRule, Field(discriminator="rule")]
Rules = Annotated[list[QualityRule], Field(max_length=QUALITY_RULES)]


class ArchiveTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table: RelationName = Field(description="Tên bảng trong schema của ứng dụng. Ví dụ: don_nghi.")
    column: ColumnName = Field(description=f"{TIME_COLUMN} Ví dụ: tao_luc.")
    keep_days: KeepDays = Field(
        description="Số ngày dòng được giữ ở bảng. Dòng cũ hơn được chuyển xuống hồ dữ liệu."
    )
    rules: Rules = Field(
        default_factory=list,
        description="Luật chất lượng mà các dòng cũ phải đạt trước khi được chuyển xuống hồ.",
    )


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    view: RelationName = Field(
        description="Tên view hoặc bảng trong schema của ứng dụng. Ví dụ: chot_don."
    )
    column: ColumnName = Field(
        description=f"{TIME_COLUMN} Lõi dùng cột này để chia các dòng theo tháng."
    )
    rules: Rules = Field(
        default_factory=list,
        description="Luật chất lượng mà các dòng của tháng phải đạt trước khi được chốt.",
    )


def duplicates(entries: list[Any], field: str, kind: str, text: str) -> list[InitErrorDetails]:
    names = [getattr(entry, field) for entry in entries]
    return [
        InitErrorDetails(
            type=PydanticCustomError(kind, text, {field: name}), loc=(index, field), input=name
        )
        for index, name in enumerate(names)
        if name in names[:index]
    ]


def blocked_address(address: IPv4Address | IPv6Address) -> bool:
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return (
        address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_unspecified
        or address.is_reserved
    )


def url_error(url: str) -> PydanticCustomError | None:
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        port = 0
    host = parts.hostname or ""
    if not host or port == 0:
        return PydanticCustomError("service_url", "Địa chỉ không hợp lệ.")
    if "@" in parts.netloc:
        return PydanticCustomError(
            "service_url",
            "Địa chỉ không được chứa tên đăng nhập hay mật khẩu. Khóa được gắn qua trường key.",
        )
    if "?" in url or "#" in url:
        return PydanticCustomError("service_url", "Địa chỉ không được có phần query hay fragment.")
    try:
        address = ip_address(host)
    except ValueError:
        address = None
    if address is None and ("." not in host.strip(".") or host.endswith(".localhost")):
        return PydanticCustomError(
            "service_url",
            'Tên máy "{host}" phải là tên miền đầy đủ, ví dụ api.example.com, hoặc địa chỉ IP.',
            {"host": host},
        )
    if address is not None and blocked_address(address):
        return PydanticCustomError(
            "service_url",
            "Lõi không gọi tới địa chỉ {host} vì đây là địa chỉ loopback, link-local, "
            "multicast hoặc địa chỉ dành riêng.",
            {"host": host},
        )
    return None


def key_prefix(app: str) -> str:
    return app.upper().replace("-", "_") + "_"


def key_error(app: str, key: str) -> PydanticCustomError | None:
    reserved = next((prefix for prefix in RESERVED_KEY_PREFIXES if key.startswith(prefix)), None)
    if reserved is not None:
        return PydanticCustomError(
            "key_reserved",
            'Tên khóa không được bắt đầu bằng "{prefix}" vì lõi dùng nhóm biến này.',
            {"prefix": reserved},
        )
    prefix = key_prefix(app)
    if not key.startswith(prefix) or key == prefix:
        return PydanticCustomError(
            "key_prefix",
            'Tên khóa phải bắt đầu bằng "{prefix}" và có thêm phần tên phía sau.',
            {"prefix": prefix},
        )
    return None


class ServiceCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: Method = Field(description="Phương thức HTTP của lời gọi.")
    path: AccessPath = Field(
        description=(
            "Đường dẫn của lời gọi, tính từ địa chỉ của service, theo cú pháp glob. "
            "Dấu * khớp với một cấp, dấu ** khớp với nhiều cấp."
        )
    )


class ExternalService(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        pattern=NAME_PATTERN,
        max_length=NAME_LENGTH,
        description=(
            "Tên service, dùng trong đường dẫn /core/ext/<tên ứng dụng>/<tên service>. "
            "Ví dụ: openrouter."
        ),
    )
    url: str = Field(
        pattern=URL_PATTERN,
        max_length=URL_LENGTH,
        description=(
            "Địa chỉ gốc của service, có thể kèm đường dẫn. Ví dụ: https://api.example.com/v1."
        ),
    )
    key: str = Field(
        pattern=KEY_PATTERN,
        max_length=KEY_LENGTH,
        description=(
            "Tên khóa của service, được nhập trên console. Tên bắt đầu bằng tên ứng dụng viết "
            "hoa, dấu gạch ngang đổi thành dấu gạch dưới. Ví dụ: NGHI_PHEP_API_KEY."
        ),
    )
    header: str = Field(
        pattern=HEADER_PATTERN,
        max_length=HEADER_LENGTH,
        description="Header mang khóa trong lời gọi tới service. Ví dụ: Authorization.",
    )
    prefix: str = Field(
        "",
        pattern=PREFIX_PATTERN,
        max_length=PREFIX_LENGTH,
        description='Phần đặt trước khóa trong header. Ví dụ: "Bearer ".',
    )
    calls: list[ServiceCall] = Field(
        min_length=1,
        max_length=SERVICE_CALLS,
        description="Các lời gọi mà service core được chuyển tới service bên ngoài.",
    )
    limit: int = Field(
        CALLS_PER_MINUTE,
        strict=True,
        ge=1,
        le=MOST_CALLS_PER_MINUTE,
        description="Số lời gọi tối đa mỗi phút của một người dùng tới service.",
    )

    @field_validator("url")
    @classmethod
    def url_points_outside_core(cls, url: str) -> str:
        error = url_error(url)
        if error is not None:
            raise error
        return url

    @field_validator("header")
    @classmethod
    def header_can_carry_key(cls, header: str) -> str:
        if header.lower() in FORBIDDEN_HEADERS:
            raise PydanticCustomError(
                "service_header",
                'Header "{header}" do service core tự đặt nên không mang khóa được.',
                {"header": header},
            )
        return header

    @field_validator("calls")
    @classmethod
    def calls_are_unique(cls, calls: list[ServiceCall]) -> list[ServiceCall]:
        pairs = [(call.method, call.path) for call in calls]
        errors = [
            InitErrorDetails(
                type=PydanticCustomError(
                    "duplicate_call",
                    "Lời gọi {method} {path} được khai báo hai lần.",
                    {"method": method, "path": path},
                ),
                loc=(index, "path"),
                input=path,
            )
            for index, (method, path) in enumerate(pairs)
            if (method, path) in pairs[:index]
        ]
        if errors:
            raise ValidationError.from_exception_data("calls", errors)
        return calls


FOLDER = TypeAdapter(Folder)
LOGO = TypeAdapter(Logo)
ROLE_NAME = TypeAdapter(RoleName)


def valid(adapter: TypeAdapter[str], value: Any) -> str | None:
    try:
        return adapter.validate_python(value)
    except ValidationError:
        return None


def role_errors(items: list[Any], app: str | None) -> list[InitErrorDetails]:
    errors = []
    seen = set()
    for index, item in enumerate(items):
        name = valid(ROLE_NAME, item.get("name")) if isinstance(item, dict) else None
        if name is None:
            continue
        if app is not None and not name.startswith(f"{app}."):
            error = PydanticCustomError(
                "role_prefix", 'Tên role phải bắt đầu bằng "{prefix}".', {"prefix": f"{app}."}
            )
        elif name in seen:
            error = PydanticCustomError(
                "duplicate_role", 'Role "{role}" được khai báo hai lần.', {"role": name}
            )
        else:
            seen.add(name)
            continue
        errors.append(InitErrorDetails(type=error, loc=(index, "name"), input=name))
    return errors


class Manifest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        title="Bản khai báo ứng dụng SaigonOS",
        json_schema_extra={"description": f"Nội dung của file {MANIFEST}."},
    )

    schema_url: str | None = Field(
        None,
        alias="$schema",
        description=(
            "Địa chỉ JSON Schema của bản khai báo. "
            "Trình soạn thảo dùng địa chỉ này để kiểm tra và gợi ý khi viết bản khai báo."
        ),
    )
    name: str = Field(
        pattern=NAME_PATTERN,
        max_length=NAME_LENGTH,
        description=(
            "Tên ứng dụng, gồm các cụm chữ thường không dấu và chữ số nối với nhau bằng "
            "một dấu gạch ngang, bắt đầu bằng chữ cái. Ví dụ: nghi-phep."
        ),
        json_schema_extra={
            "not": {
                "anyOf": [
                    {"enum": sorted(RESERVED_NAMES)},
                    {"pattern": f"^{RESERVED_PREFIX}"},
                ]
            }
        },
    )
    title: str = Field(
        pattern=TEXT_PATTERN, max_length=TITLE_LENGTH, description="Tên hiển thị của ứng dụng."
    )
    version: str = Field(
        pattern=VERSION_PATTERN,
        max_length=VERSION_LENGTH,
        description="Phiên bản của ứng dụng theo Semantic Versioning, ví dụ 1.0.0.",
    )
    roles: list[Role] = Field(min_length=1, description="Các realm role của ứng dụng.")
    entities: list[Entity] = Field(
        default_factory=list,
        max_length=ENTITIES,
        description=(
            "Mô hình dữ liệu của ứng dụng. Khi cài đặt, lõi tạo bảng, Row-Level Security và API "
            "cho mỗi thực thể. Ứng dụng không có thư mục ui thì lõi phục vụ màn hình danh sách "
            "và nhập liệu sinh từ mô hình."
        ),
    )
    home: list[Block] = Field(
        default_factory=list,
        max_length=BLOCKS,
        description=(
            "Trang chủ của ứng dụng sinh từ entities, gồm các khối số liệu, biểu đồ, danh sách "
            "ngắn và đoạn chữ. Số liệu được tính theo quyền của người xem."
        ),
    )
    menu: list[MenuItem] = Field(
        default_factory=list,
        max_length=MENU,
        description=(
            "Các mục của menu, theo thứ tự. Không khai thì menu gồm trang chủ và mọi thực thể."
        ),
    )
    color: AppColor = Field(
        "green",
        description="Màu chính của ứng dụng sinh từ entities: " + ", ".join(COLORS) + ".",
    )
    logo: Logo | None = Field(
        None,
        description=(
            "File logo hiện trên menu, tính từ thư mục ứng dụng, tối đa 200 KB. Ví dụ: logo.png."
        ),
    )
    database: Folder | None = Field(
        None, description="Thư mục chứa file SQL, tính từ thư mục ứng dụng."
    )
    processes: Folder | None = Field(
        None, description="Thư mục chứa file BPMN, tính từ thư mục ứng dụng."
    )
    ui: Folder | None = Field(
        None,
        description=(
            "Thư mục chứa giao diện, tính từ thư mục ứng dụng. Thư mục phải có file index.html."
        ),
    )
    data: Folder | None = Field(
        None,
        description=(
            "Thư mục chứa các dòng có sẵn, tính từ thư mục ứng dụng. File <tên thực thể>.json là "
            "một mảng các dòng, được thêm vào bảng khi bảng được tạo."
        ),
    )
    access: list[AccessRule] = Field(
        default_factory=list,
        max_length=ACCESS_RULES,
        description=(
            "Các luật truy cập API của ứng dụng. OPA kiểm tra các luật này ở API Gateway. "
            "Lời gọi khớp phương thức và đường dẫn của một luật phải đạt mọi điều kiện của luật."
        ),
    )
    search: list[SearchTable] = Field(
        default_factory=list,
        max_length=SEARCH_TABLES,
        description=(
            "Các bảng cần tìm kiếm toàn văn. Khi cài đặt, lõi tạo index GIN và hàm "
            "search_<bảng> cho mỗi bảng. Hàm này tìm không phân biệt có dấu hay không dấu."
        ),
    )
    archive: list[ArchiveTable] = Field(
        default_factory=list,
        max_length=ARCHIVE_TABLES,
        description=(
            "Các bảng có dòng cũ được chuyển xuống hồ dữ liệu. Mỗi giờ, lõi chuyển các dòng "
            "cũ hơn keep_days ngày sang file Parquet rồi xóa các dòng này khỏi bảng."
        ),
    )
    snapshots: list[Snapshot] = Field(
        default_factory=list,
        max_length=SNAPSHOTS,
        description=(
            "Các view hoặc bảng được chốt số liệu theo tháng. Khi một tháng kết thúc, lõi ghi "
            "các dòng của tháng đó vào một file Parquet không bị ghi đè."
        ),
    )
    services: list[ExternalService] = Field(
        default_factory=list,
        max_length=SERVICES,
        description=(
            "Các service bên ngoài mà ứng dụng gọi qua service core. Service core gắn khóa "
            "lưu trong OpenBao vào lời gọi, nên khóa không tới trình duyệt."
        ),
    )

    @property
    def runs_processes(self) -> bool:
        return self.processes is not None or any(item.workflow for item in self.entities)

    @property
    def has_pages(self) -> bool:
        return self.ui is not None or bool(self.entities)

    @field_validator("name")
    @classmethod
    def name_is_free(cls, name: str) -> str:
        if name.startswith(RESERVED_PREFIX):
            raise PydanticCustomError(
                "reserved_prefix",
                'Tên ứng dụng không được bắt đầu bằng "{prefix}".',
                {"prefix": RESERVED_PREFIX},
            )
        if name in RESERVED_NAMES:
            raise PydanticCustomError(
                "reserved_name",
                'Tên "{name}" đã được lõi dùng. Hãy chọn tên khác.',
                {"name": name},
            )
        return name

    @field_validator("roles", mode="wrap")
    @classmethod
    def roles_belong_to_app(
        cls, value: Any, handler: ValidatorFunctionWrapHandler, info: ValidationInfo
    ) -> list[Role]:
        errors: list[InitErrorDetails] = []
        try:
            roles = handler(value)
        except ValidationError as error:
            errors = [
                InitErrorDetails(
                    type=detail["type"],
                    loc=detail["loc"],
                    input=detail["input"],
                    ctx=detail.get("ctx", {}),
                )
                for detail in error.errors()
            ]
        if isinstance(value, list):
            errors += role_errors(value, info.data.get("name"))
        if errors:
            errors.sort(key=lambda error: error["loc"][:1])
            raise ValidationError.from_exception_data("roles", errors)
        return roles

    @field_validator("access")
    @classmethod
    def access_uses_roles_of_app(
        cls, access: list[AccessRule], info: ValidationInfo
    ) -> list[AccessRule]:
        roles = info.data.get("roles")
        if roles is None:
            return access
        declared = {role.name for role in roles}
        errors = [
            InitErrorDetails(
                type=PydanticCustomError(
                    "access_role",
                    'Role "{role}" chưa được khai báo trong roles của ứng dụng.',
                    {"role": name},
                ),
                loc=(index, "roles", position),
                input=name,
            )
            for index, rule in enumerate(access)
            for position, name in enumerate(rule.roles or [])
            if name not in declared
        ]
        if errors:
            raise ValidationError.from_exception_data("access", errors)
        return access

    @field_validator("entities")
    @classmethod
    def entities_fit_together(cls, entities: list[Entity], info: ValidationInfo) -> list[Entity]:
        roles = info.data.get("roles")
        names = None if roles is None else {role.name for role in roles}
        errors = entity_errors(entities, names)
        if errors:
            raise ValidationError.from_exception_data("entities", errors)
        return entities

    @field_validator("home")
    @classmethod
    def home_uses_entities_of_app(cls, home: list[Block], info: ValidationInfo) -> list[Block]:
        entities, roles = info.data.get("entities"), info.data.get("roles")
        if entities is not None and roles is not None:
            errors = home_errors(home, entities, {role.name for role in roles})
            if errors:
                raise ValidationError.from_exception_data("home", errors)
        return home

    @field_validator("menu")
    @classmethod
    def menu_opens_pages_of_app(cls, menu: list[MenuItem], info: ValidationInfo) -> list[MenuItem]:
        entities, home = info.data.get("entities"), info.data.get("home")
        if entities is not None:
            errors = menu_errors(menu, entities, home != [])
            if errors:
                raise ValidationError.from_exception_data("menu", errors)
        return menu

    @field_validator("search")
    @classmethod
    def search_tables_are_unique(
        cls, search: list[SearchTable], info: ValidationInfo
    ) -> list[SearchTable]:
        errors = duplicates(search, "table", "duplicate_table", DUPLICATE_TABLE)
        entities = {entity.name: entity for entity in info.data.get("entities") or []}
        errors += [
            InitErrorDetails(
                type=PydanticCustomError(
                    "field_viewers",
                    'Cột "{column}" chỉ một số vai trò được xem nên không tìm kiếm được.',
                    {"column": column},
                ),
                loc=(index, "columns", place),
                input=column,
            )
            for index, table in enumerate(search)
            for place, column in enumerate(table.columns)
            if table.table in entities
            and column in [field.name for field in entities[table.table].masked]
        ]
        if errors:
            raise ValidationError.from_exception_data("search", errors)
        return search

    @field_validator("archive")
    @classmethod
    def archive_tables_are_unique(cls, archive: list[ArchiveTable]) -> list[ArchiveTable]:
        errors = duplicates(archive, "table", "duplicate_table", DUPLICATE_TABLE)
        if errors:
            raise ValidationError.from_exception_data("archive", errors)
        return archive

    @field_validator("snapshots")
    @classmethod
    def snapshot_views_are_unique(cls, snapshots: list[Snapshot]) -> list[Snapshot]:
        errors = duplicates(
            snapshots, "view", "duplicate_view", 'View "{view}" được khai báo hai lần.'
        )
        if errors:
            raise ValidationError.from_exception_data("snapshots", errors)
        return snapshots

    @field_validator("services")
    @classmethod
    def services_use_keys_of_app(
        cls, services: list[ExternalService], info: ValidationInfo
    ) -> list[ExternalService]:
        errors = duplicates(
            services, "name", "duplicate_service", 'Service "{name}" được khai báo hai lần.'
        )
        app = info.data.get("name")
        if app is not None:
            errors += [
                InitErrorDetails(type=error, loc=(index, "key"), input=service.key)
                for index, service in enumerate(services)
                if (error := key_error(app, service.key)) is not None
            ]
        if errors:
            errors.sort(key=lambda error: error["loc"])
            raise ValidationError.from_exception_data("services", errors)
        return services

    @model_validator(mode="after")
    def automations_call_declared_services(self) -> "Manifest":
        errors = [
            InitErrorDetails(
                type=PydanticCustomError("automation", "{problem}", {"problem": text}),
                loc=("entities", *path),
                input=None,
            )
            for path, text in service_flaws(self.entities, self.services)
        ]
        if errors:
            raise ValidationError.from_exception_data("entities", errors)
        return self


class Problem(NamedTuple):
    location: str
    message: str

    def __str__(self) -> str:
        return f"{self.location}: {self.message}" if self.location else self.message


class Checked(NamedTuple):
    manifest: Manifest | None
    problems: list[Problem]
    warnings: tuple[Problem, ...] = ()


class DuplicateKeyError(ValueError):
    pass


class WithoutTitles(GenerateJsonSchema):
    def field_title_should_be_set(self, schema: core_schema.CoreSchemaType) -> bool:
        return False


def schema() -> dict[str, Any]:
    return {"$schema": DIALECT, **Manifest.model_json_schema(schema_generator=WithoutTitles)}


def schema_text() -> str:
    return json.dumps(schema(), ensure_ascii=False, indent=2) + "\n"


def without_rule_kind(loc: tuple[str | int, ...]) -> tuple[str | int, ...]:
    return tuple(
        part
        for index, part in enumerate(loc)
        if not (
            part in RULE_KINDS
            and index >= 2
            and loc[index - 2] == "rules"
            and isinstance(loc[index - 1], int)
        )
    )


def location(loc: tuple[str | int, ...]) -> str:
    text = ""
    for part in without_rule_kind(loc):
        if isinstance(part, int):
            text += f"[{part}]"
        else:
            text += f".{part}" if text else part
    return text


def message(error: Any) -> str:
    kind = error["type"]
    if kind in CUSTOM_ERRORS:
        return error["msg"]
    if kind == "model_type" and not error["loc"]:
        return "Nội dung của bản khai báo phải là một đối tượng JSON."
    path = tuple(part for part in without_rule_kind(error["loc"]) if isinstance(part, str))
    if kind == "string_pattern_mismatch":
        return RULES.get(path, WRONG_SHAPE)
    if kind == "literal_error" and path in LITERALS:
        return LITERALS[path]
    return MESSAGES.get(kind, "Giá trị không hợp lệ.").format(**error.get("ctx", {}))


def without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise DuplicateKeyError(key)
        result[key] = value
    return result


def json_problem(error: json.JSONDecodeError) -> Problem:
    text = f"File {MANIFEST} không phải JSON hợp lệ ở dòng {error.lineno}, cột {error.colno}"
    detail = JSON_MESSAGES.get(error.msg)
    return Problem("", f"{text}: {detail}." if detail else f"{text}.")


def read_manifest(folder: Path) -> tuple[Any, Problem | None]:
    path = folder / MANIFEST
    if path.is_symlink():
        return None, Problem("", f"File {MANIFEST} là symlink. Hãy dùng file thật.")
    if not path.exists():
        return None, Problem("", f"Không tìm thấy file {MANIFEST} trong thư mục ứng dụng.")
    if not path.is_file():
        return None, Problem("", f"{MANIFEST} không phải file thường.")
    try:
        content = path.read_bytes()
    except OSError:
        return None, Problem("", f"Không đọc được file {MANIFEST}.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None, Problem("", f"File {MANIFEST} phải được lưu bằng bảng mã UTF-8.")
    try:
        return json.loads(text, object_pairs_hook=without_duplicates), None
    except DuplicateKeyError as error:
        return None, Problem(
            "", f'Trường "{error}" được khai báo hai lần trong cùng một đối tượng.'
        )
    except json.JSONDecodeError as error:
        return None, json_problem(error)


def scan(path: Path | str) -> list[os.DirEntry[str]]:
    with os.scandir(path) as found:
        return sorted(found, key=lambda entry: entry.name)


def logo_problem(root: Path, logo: str) -> str | None:
    path = root / logo
    if path.is_symlink() or not path.is_file() or not os.access(path, os.R_OK):
        return f'Không tìm thấy file "{logo}".'
    if path.stat().st_size > LOGO_SIZE:
        return f'File "{logo}" lớn hơn {LOGO_SIZE // 1024} KB.'
    return None


def content_problems(relative: PurePosixPath, entries: list[os.DirEntry[str]]) -> list[str]:
    problems = []
    for entry in entries:
        path = relative / entry.name
        if entry.is_symlink():
            problems.append(f'"{path}" là symlink. Thư mục đã khai không được chứa symlink.')
        elif entry.is_dir(follow_symlinks=False):
            if os.access(entry.path, os.R_OK | os.X_OK):
                problems += content_problems(path, scan(entry.path))
            else:
                problems.append(f'Không mở được thư mục "{path}".')
        elif not entry.is_file(follow_symlinks=False):
            problems.append(f'"{path}" không phải file thường hay thư mục.')
        elif not os.access(entry.path, os.R_OK):
            problems.append(f'Không đọc được file "{path}".')
    return problems


def folder_problems(root: Path, field: str, value: str) -> list[str]:
    relative = PurePosixPath(value.rstrip("/"))
    current = PurePosixPath()
    for part in relative.parts:
        current /= part
        path = root / current
        if path.is_symlink():
            return [f'"{current}" là symlink. Thư mục đã khai không được là symlink.']
        if not path.exists():
            return [f'Không tìm thấy thư mục "{relative}".']
        if not path.is_dir():
            return [f'"{current}" không phải thư mục.']
    if not os.access(root / relative, os.R_OK | os.X_OK):
        return [f'Không mở được thư mục "{relative}".']
    entries = scan(root / relative)
    problems = content_problems(relative, entries)
    pattern, missing = REQUIRED_FILES[field]
    files = [entry.name for entry in entries if not entry.is_dir(follow_symlinks=False)]
    if not any(fnmatchcase(name, pattern) for name in files):
        problems.append(f'Thư mục "{relative}" {missing}.')
    return problems


def overlap(first: PurePosixPath, second: PurePosixPath) -> bool:
    return first == second or first in second.parents or second in first.parents


def process_problem(folder: PurePosixPath, finding: Finding) -> Problem:
    where = f'"{folder / finding.file}"'
    if finding.line is not None:
        where += f", dòng {finding.line}"
    return Problem("processes", f"{where}: {finding.message}")


def check_app(folder: Path) -> Checked:
    data, problem = read_manifest(folder)
    if problem is not None:
        return Checked(None, [problem])
    manifest = None
    problems = []
    try:
        manifest = Manifest.model_validate(data)
    except ValidationError as error:
        problems += [Problem(location(detail["loc"]), message(detail)) for detail in error.errors()]
    if not isinstance(data, dict):
        return Checked(None, problems)
    folders = {}
    for field in REQUIRED_FILES:
        value = valid(FOLDER, data.get(field))
        if value is not None:
            folders[field] = PurePosixPath(value.rstrip("/"))
            problems += [Problem(field, text) for text in folder_problems(folder, field, value)]
    logo = valid(LOGO, data.get("logo"))
    problem_of_logo = logo and logo_problem(folder, logo)
    if problem_of_logo:
        problems.append(Problem("logo", problem_of_logo))
    for (first, first_path), (second, second_path) in combinations(folders.items(), 2):
        if overlap(first_path, second_path):
            text = f"Thư mục của {first} và {second} trùng nhau hoặc nằm trong nhau."
            problems.append(Problem(second, text))
    warnings: list[Problem] = []
    processes = folders.get("processes")
    if processes is not None and all(problem.location != "processes" for problem in problems):
        app = None if manifest is None else manifest.name
        roles = None if manifest is None else [role.name for role in manifest.roles]
        report = check_processes(folder / processes, app, roles)
        problems += [process_problem(processes, finding) for finding in report.problems]
        warnings += [process_problem(processes, finding) for finding in report.warnings]
    if manifest is not None and "data" in folders:
        found = starts_in(folder / folders["data"], manifest.entities)
        problems += [
            Problem("data", f"File {name}: {text}")
            for name, text in found.items()
            if isinstance(text, str)
        ]
    if manifest is not None:
        warnings += [
            Problem(f"services[{index}].url", PLAIN_HTTP)
            for index, service in enumerate(manifest.services)
            if service.url.startswith("http://")
        ]
    return Checked(None if problems else manifest, problems, tuple(warnings))
