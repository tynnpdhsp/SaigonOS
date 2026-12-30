# SPDX-License-Identifier: Apache-2.0
import fcntl
import threading

import pytest

from saigonos_core import app_folders
from saigonos_core.app_folders import (
    LOCK_FILE,
    keep_new,
    locked,
    put_in_place,
    remove_copy,
    restore_old,
)
from saigonos_core.manifest import MANIFEST, Manifest

APP = Manifest.model_validate(
    {
        "name": "don-tu",
        "title": "Đơn từ",
        "version": "1.2.0",
        "roles": [{"name": "don-tu.can-bo", "description": "Xử lý đơn"}],
        "database": "database",
        "ui": "web/dist/",
        "data": "data/",
    }
)


@pytest.fixture
def apps(tmp_path):
    folder = tmp_path / "apps"
    folder.mkdir()
    return folder


def source(tmp_path, text):
    folder = tmp_path / f"goi-{text}"
    (folder / "database").mkdir(parents=True)
    (folder / "web" / "dist").mkdir(parents=True)
    (folder / "data").mkdir()
    (folder / MANIFEST).write_text(text, encoding="utf-8")
    (folder / "web" / "dist" / "index.html").write_text(text, encoding="utf-8")
    (folder / "ghi-chu.txt").write_text("không chép", encoding="utf-8")
    return folder


def names(folder):
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))


def version(apps):
    return (apps / "don-tu" / MANIFEST).read_text(encoding="utf-8")


def test_only_manifest_and_declared_folders_are_put_in_place(tmp_path, apps):
    put_in_place(source(tmp_path, "mot"), apps, APP)
    keep_new(apps, "don-tu")

    assert names(apps) == [
        "don-tu",
        "don-tu/data",
        "don-tu/database",
        f"don-tu/{MANIFEST}",
        "don-tu/web",
        "don-tu/web/dist",
        "don-tu/web/dist/index.html",
    ]


@pytest.mark.parametrize("logo", ["anh/logo.png", "data/logo.png"], ids=["rieng", "trong-data"])
def test_logo_goes_with_the_app(tmp_path, apps, logo):
    folder = source(tmp_path, "mot")
    (folder / logo).parent.mkdir(exist_ok=True)
    (folder / logo).write_bytes(b"\x89PNG")

    put_in_place(folder, apps, APP.model_copy(update={"logo": logo}))

    assert (apps / "don-tu" / logo).read_bytes() == b"\x89PNG"


def test_old_version_comes_back_after_failure(tmp_path, apps):
    put_in_place(source(tmp_path, "mot"), apps, APP)
    restore_old(apps, "don-tu")
    assert names(apps) == []

    put_in_place(source(tmp_path, "hai"), apps, APP)
    keep_new(apps, "don-tu")
    put_in_place(source(tmp_path, "ba"), apps, APP)
    assert version(apps) == "ba"
    restore_old(apps, "don-tu")

    assert version(apps) == "hai"
    assert not (apps / ".don-tu.old").exists()


def test_version_left_by_interrupted_install_is_the_last_good_one(tmp_path, apps):
    put_in_place(source(tmp_path, "tot"), apps, APP)
    keep_new(apps, "don-tu")
    put_in_place(source(tmp_path, "do-dang"), apps, APP)
    (apps / ".don-tu.new").mkdir()

    put_in_place(source(tmp_path, "loi"), apps, APP)
    restore_old(apps, "don-tu")

    assert version(apps) == "tot"


def test_failed_move_leaves_installed_version_alone(tmp_path, apps, monkeypatch):
    put_in_place(source(tmp_path, "tot"), apps, APP)
    keep_new(apps, "don-tu")

    def broken(*args):
        raise OSError("hết chỗ")

    monkeypatch.setattr(app_folders, "move_app", broken)
    with pytest.raises(OSError, match="hết chỗ"):
        put_in_place(source(tmp_path, "loi"), apps, APP)

    assert version(apps) == "tot"
    assert not (apps / ".don-tu.new").exists()


def test_remove_copy_clears_every_folder_of_app(tmp_path, apps):
    put_in_place(source(tmp_path, "mot"), apps, APP)
    (apps / ".don-tu.old").mkdir()
    (apps / "khac").mkdir()

    remove_copy(apps, "don-tu")

    assert names(apps) == ["khac"]


def test_second_job_waits_for_first(apps):
    waited, entered = threading.Event(), threading.Event()

    def second():
        with locked(apps, waited.set):
            entered.set()

    with (apps / LOCK_FILE).open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        worker = threading.Thread(target=second)
        worker.start()
        assert waited.wait(5)
        assert not entered.is_set()
    worker.join(5)

    assert entered.is_set()
