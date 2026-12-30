# SPDX-License-Identifier: Apache-2.0
import hashlib

import pytest

from saigonos_core.app_database import AppState
from saigonos_core.manifest import Manifest
from saigonos_core.model_sql import STORED
from saigonos_core.plans import PlannedRole, plan_of, steps_of

SQL = "CREATE TABLE don (id bigint);\n"
DATA = {
    "name": "don-tu",
    "title": "Đơn từ",
    "version": "1.2.0",
    "roles": [
        {"name": "don-tu.can-bo", "description": "Xử lý đơn"},
        {"name": "don-tu.nguoi-gui", "description": "Gửi đơn"},
    ],
    "database": "database",
    "processes": "processes",
    "ui": "ui",
    "services": [
        {
            "name": "ai",
            "url": "https://ai.example.com",
            "key": "DON_TU_AI_KEY",
            "header": "Authorization",
            "calls": [{"method": "POST", "path": "/chat"}],
        }
    ],
}


@pytest.fixture
def folder(tmp_path):
    for name in ("database", "processes", "ui"):
        (tmp_path / name).mkdir()
    for name in ("0001_don.sql", "0002_chi_muc.sql"):
        (tmp_path / "database" / name).write_text(SQL, encoding="utf-8")
    (tmp_path / "processes" / "duyet.bpmn").write_text("<xml/>", encoding="utf-8")
    return tmp_path


def state(**changes):
    values = {
        "version": "1.1.0",
        "removed": False,
        "roles": frozenset({"don-tu.can-bo"}),
        "keys": frozenset({"DON_TU_AI_KEY"}),
        "applied": {"0001_don.sql": hashlib.sha256(SQL.encode()).hexdigest()},
        "model": [],
    }
    return AppState(**(values | changes))


def test_plan_of_new_app_lists_everything_it_adds(folder):
    plan = plan_of(Manifest.model_validate(DATA), folder, None)

    assert (plan.name, plan.title, plan.version) == ("don-tu", "Đơn từ", "1.2.0")
    assert (plan.installed, plan.removed, plan.problems) == (None, False, [])
    assert plan.roles == [
        PlannedRole(name="don-tu.can-bo", description="Xử lý đơn", new=True),
        PlannedRole(name="don-tu.nguoi-gui", description="Gửi đơn", new=True),
    ]
    assert plan.sql == ["0001_don.sql", "0002_chi_muc.sql"]
    assert plan.processes == ["duyet.bpmn"]
    assert plan.ui is True
    assert plan.warnings == [
        "Service ai cần khóa DON_TU_AI_KEY. Hãy thêm khóa vào file .env của máy chủ "
        "rồi chạy lệnh saigonos up."
    ]


def test_plan_of_update_lists_only_what_changes(folder):
    old = frozenset({"don-tu.can-bo", "don-tu.van-thu"})

    plan = plan_of(Manifest.model_validate(DATA), folder, state(roles=old))

    assert plan.installed == "1.1.0"
    assert [role.name for role in plan.roles if role.new] == ["don-tu.nguoi-gui"]
    assert plan.dropped_roles == ["don-tu.van-thu"]
    assert plan.sql == ["0002_chi_muc.sql"]
    assert (plan.problems, plan.warnings) == ([], [])


def test_plan_refuses_changed_sql_file_and_warns_about_older_version(folder):
    old = state(version="1.10.0", applied={"0001_don.sql": "mã băm khác"}, removed=True)

    plan = plan_of(Manifest.model_validate(DATA), folder, old)

    assert plan.removed is True
    assert len(plan.problems) == 1
    assert plan.problems[0].startswith("File 0001_don.sql đã được chạy trước đó")
    assert plan.warnings == ["Gói này là phiên bản 1.2.0, cũ hơn phiên bản 1.10.0 đang cài đặt."]


def test_app_without_folders_has_short_plan(tmp_path):
    data = {key: DATA[key] for key in ("name", "title", "version", "roles")}

    plan = plan_of(Manifest.model_validate(data), tmp_path, None)

    assert (plan.sql, plan.processes, plan.warnings, plan.ui) == ([], [], [], False)


ENTITY = {
    "name": "loai_don",
    "title": "Loại đơn",
    "fields": [{"name": "ten", "title": "Tên"}, {"name": "ghi_chu", "title": "Ghi chú"}],
    "access": [{"roles": ["don-tu.can-bo"], "allow": ["read"]}],
}


def test_plan_lists_changes_of_model(folder):
    data = {key: DATA[key] for key in ("name", "title", "version", "roles")}
    new = Manifest.model_validate(data | {"entities": [ENTITY]})
    kept = STORED.validate_python([{"entity": ENTITY}])
    dropped = Manifest.model_validate(
        data | {"entities": [ENTITY | {"fields": ENTITY["fields"][:1]}]}
    )

    added = plan_of(new, folder, None)

    assert (added.model, added.ui) == (["Thêm bảng Loại đơn (loai_don) có 2 trường."], True)
    assert plan_of(new, folder, state(model=kept)).model == []
    assert plan_of(dropped, folder, state(model=kept)).model == [
        "Bỏ trường Ghi chú (ghi_chu) khỏi bảng Loại đơn, dữ liệu đã nhập được giữ lại."
    ]


def test_plan_refuses_model_that_cannot_change(folder):
    fields = [ENTITY["fields"][0], {"name": "ghi_chu", "title": "Ghi chú", "type": "date"}]
    manifest = Manifest.model_validate(DATA | {"entities": [ENTITY | {"fields": fields}]})

    plan = plan_of(manifest, folder, state(model=STORED.validate_python([{"entity": ENTITY}])))

    assert plan.problems == [
        "Trường Ghi chú của bảng Loại đơn đang có kiểu text, không đổi được sang date. "
        "Hãy thêm một trường mới."
    ]


def test_steps_tell_what_installing_does(folder):
    manifest = Manifest.model_validate(DATA | {"entities": [ENTITY]})
    done = {name: hashlib.sha256(SQL.encode()).hexdigest() for name in ("0001_don.sql",)}

    steps = steps_of(plan_of(manifest, folder, state(applied=done)))

    assert steps == [
        "Đổi từ phiên bản 1.1.0 sang 1.2.0.",
        "Thêm bảng Loại đơn (loai_don) có 2 trường.",
        "Chạy file 0002_chi_muc.sql.",
        "Thêm role don-tu.nguoi-gui.",
    ]


@pytest.mark.parametrize(
    ("old", "first"),
    [
        (None, ["Cài đặt mới ứng dụng."]),
        (state(removed=True), ["Cài đặt lại ứng dụng đã gỡ, dữ liệu cũ được dùng tiếp."]),
        (state(version="1.2.0", roles=frozenset({"don-tu.can-bo", "don-tu.nguoi-gui"})), []),
    ],
    ids=["moi", "da-go", "cung-phien-ban"],
)
def test_first_step_depends_on_installed_version(tmp_path, old, first):
    data = {key: DATA[key] for key in ("name", "title", "version", "roles")}

    steps = steps_of(plan_of(Manifest.model_validate(data), tmp_path, old))

    assert [step for step in steps if "role" not in step] == first
