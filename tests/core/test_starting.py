# SPDX-License-Identifier: Apache-2.0
import json

import pytest
from pydantic import TypeAdapter

from saigonos_core import starting
from saigonos_core.entities import Entity
from saigonos_core.starting import Start, fresh_starts, rows_problem, starts_in

ROOM = {
    "name": "phong",
    "title": "Phòng",
    "fields": [
        {"name": "ten", "title": "Tên phòng", "required": True, "unique": True},
        {"name": "suc_chua", "title": "Sức chứa", "type": "integer", "default": 10},
        {"name": "ngay_mo", "title": "Ngày mở", "type": "date", "default": "today"},
        {"name": "chuyen_dung", "title": "Chuyên dùng", "type": "boolean"},
        {"name": "thuoc_phong", "title": "Thuộc phòng", "type": "reference", "entity": "phong"},
        {"name": "gap_doi", "title": "Gấp đôi", "type": "formula", "formula": "suc_chua * 2"},
    ],
}
PART = {
    "name": "ghe",
    "title": "Ghế",
    "part_of": "phong",
    "fields": [{"name": "ma", "title": "Mã"}],
}
ENTITIES = TypeAdapter(list[Entity]).validate_python([ROOM, PART])
[PLACE, CHAIR] = ENTITIES


def test_missing_values_take_default_of_field():
    start = Start(PLACE, [{"ten": "Phòng 1", "suc_chua": 8}, {"ten": "Phòng 2", "ngay_mo": None}])

    assert start.line == "Thêm 2 dòng có sẵn vào bảng Phòng."
    assert start.query == (
        'INSERT INTO "phong" ("ten", "suc_chua", "ngay_mo") '
        'SELECT made."ten", '
        "CASE WHEN given ? 'suc_chua' THEN made.\"suc_chua\" ELSE 10 END, "
        "CASE WHEN given ? 'ngay_mo' THEN made.\"ngay_mo\" "
        "ELSE (now() AT TIME ZONE core.system_timezone())::date END "
        "FROM jsonb_array_elements($1::jsonb) WITH ORDINALITY AS list (given, place) "
        'CROSS JOIN LATERAL jsonb_populate_record(NULL::"phong", given) AS made ORDER BY place'
    )


@pytest.mark.parametrize(
    ("rows", "problem"),
    [
        ([], "File phải là một mảng JSON gồm các dòng, mỗi dòng là một đối tượng."),
        ({"ten": "Phòng 1"}, "File phải là một mảng JSON gồm các dòng, mỗi dòng là một đối tượng."),
        (["Phòng 1"], "File phải là một mảng JSON gồm các dòng, mỗi dòng là một đối tượng."),
        ([{"ten": "Phòng 1"}] * 5001, "Mỗi bảng nhận tối đa 5.000 dòng có sẵn."),
        (
            [{"ten": "Phòng 1", "gap_doi": 4}],
            "Dòng 1 có trường gap_doi không nhận dữ liệu có sẵn.",
        ),
        (
            [{"ten": "Phòng 1", "thuoc_phong": 1}],
            "Dòng 1 có trường thuoc_phong không nhận dữ liệu có sẵn.",
        ),
        ([{"ten": "Phòng 1"}, {}], "Dòng 2 chưa có giá trị của trường Tên phòng."),
        (
            [{"ten": "Phòng 1"}, {"ten": "Phòng 2"}, {"ten": "Phòng 1"}],
            "Trường Tên phòng không được trùng nhưng dòng 3 và dòng 1 có cùng giá trị.",
        ),
        ([{"ten": "Phòng 1"}, {"ten": "Phòng 2", "suc_chua": 10}], None),
    ],
    ids=[
        *("trong", "khong-phai-mang", "khong-phai-dong", "qua-nhieu", "truong-tinh"),
        *("truong-lien-ket", "thieu-ten", "trung-ten", "dung"),
    ],
)
def test_rows_are_checked_before_installing(rows, problem):
    assert rows_problem(PLACE, rows) == problem


def test_each_file_belongs_to_one_table_that_takes_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(starting, "LARGEST", 60)
    (tmp_path / "phong.json").write_text(json.dumps([{"ten": "Phòng 1"}]), encoding="utf-8")
    (tmp_path / "ghe.json").write_text("[]", encoding="utf-8")
    (tmp_path / "ban.json").write_text("[]", encoding="utf-8")
    (tmp_path / "ghi-chu.txt").write_text("bỏ qua", encoding="utf-8")

    found = starts_in(tmp_path, ENTITIES)

    assert found == {
        "ban.json": "Không có bảng ban trong entities để nhận dữ liệu.",
        "ghe.json": "Bảng con không nhận dữ liệu có sẵn.",
        "phong.json": Start(PLACE, [{"ten": "Phòng 1"}]),
    }
    (tmp_path / "phong.json").write_text("[" + " " * 60 + "]", encoding="utf-8")
    assert starts_in(tmp_path, ENTITIES)["phong.json"] == "File dữ liệu có tối đa 20 MB."
    (tmp_path / "phong.json").write_text("[{", encoding="utf-8")
    assert starts_in(tmp_path, ENTITIES)["phong.json"] == starting.NOT_ROWS


def test_rows_are_added_only_when_their_table_is_new(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "phong.json").write_text('[{"ten": "Phòng 1"}]', encoding="utf-8")

    assert fresh_starts(tmp_path, "data/", ENTITIES, set()) == [Start(PLACE, [{"ten": "Phòng 1"}])]
    assert fresh_starts(tmp_path, "data/", ENTITIES, {"phong"}) == []
    assert fresh_starts(tmp_path, None, ENTITIES, set()) == []


def test_row_is_called_by_its_name():
    start = Start(PLACE, [])

    assert start.name_of({"ten": "Hội trường"}) == " (Hội trường)"
    assert start.name_of({}) == ""
