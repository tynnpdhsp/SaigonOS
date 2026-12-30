# SPDX-License-Identifier: Apache-2.0
import io
import tarfile
import zipfile

import pytest

from saigonos_core import packages
from saigonos_core.manifest import MANIFEST
from saigonos_core.packages import PackageError, unpack

FILES = {
    MANIFEST: b"{}",
    "ui/index.html": b"<!doctype html>\n",
    "database/0001_don.sql": b"SELECT 1;\n",
}


def tar_package(path, files, *others):
    with tarfile.open(path, "w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(content), 0o600
            archive.addfile(info, io.BytesIO(content))
        for info in others:
            archive.addfile(info)
    return path


def zip_package(path, files, *others):
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in files.items():
            archive.writestr(name, content)
        for info, content in others:
            archive.writestr(info, content)
    return path


def inside(folder, files):
    return {f"{folder}/{name}": content for name, content in files.items()}


def tree(folder):
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


@pytest.mark.parametrize("pack", [tar_package, zip_package], ids=["tar", "zip"])
@pytest.mark.parametrize("folder", [None, "don-tu", "."], ids=["goc", "thu-muc-con", "dau-cham"])
def test_app_is_found_at_top_or_in_single_folder(tmp_path, pack, folder):
    files = FILES if folder is None else inside(folder, FILES)
    package = pack(tmp_path / "goi", files | {"__MACOSX/._ui": b"rac"})

    root = unpack(package, tmp_path / "app")

    assert tree(root) == FILES
    assert (root / "ui" / "index.html").stat().st_mode & 0o777 == 0o644
    assert not (tmp_path / "app" / "__MACOSX").exists()


@pytest.mark.parametrize("pack", [tar_package, zip_package], ids=["tar", "zip"])
@pytest.mark.parametrize("name", ["../ngoai.txt", "/etc/passwd", "ui/../../ngoai.txt", "ui\\a.js"])
def test_path_outside_folder_is_refused(tmp_path, pack, name):
    package = pack(tmp_path / "goi", FILES | {name: b"x"})

    with pytest.raises(PackageError, match="đường dẫn không hợp lệ"):
        unpack(package, tmp_path / "app")

    assert not (tmp_path / "ngoai.txt").exists()


def link(kind):
    info = tarfile.TarInfo("ui/lien-ket")
    info.type, info.linkname = kind, "/etc/passwd"
    return info


@pytest.mark.parametrize(
    "kind", [tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE], ids=["mem", "cung", "fifo"]
)
def test_tar_with_link_or_device_is_refused(tmp_path, kind):
    package = tar_package(tmp_path / "goi", FILES, link(kind))

    with pytest.raises(PackageError, match="ui/lien-ket là loại khác"):
        unpack(package, tmp_path / "app")


def test_zip_with_symlink_is_refused(tmp_path):
    info = zipfile.ZipInfo("ui/lien-ket")
    info.external_attr = 0o120777 << 16
    package = zip_package(tmp_path / "goi", FILES, (info, b"/etc/passwd"))

    with pytest.raises(PackageError, match="ui/lien-ket là loại khác"):
        unpack(package, tmp_path / "app")


def test_file_that_is_not_archive_or_is_damaged_is_refused(tmp_path):
    other = tmp_path / "goi.txt"
    other.write_bytes(b"khong phai goi")
    whole = tar_package(tmp_path / "goi", FILES).read_bytes()
    damaged = tmp_path / "goi-hong"
    damaged.write_bytes(whole[: len(whole) // 2])

    with pytest.raises(PackageError, match=r"phải là file \.zip hoặc \.tar\.gz"):
        unpack(other, tmp_path / "mot")
    with pytest.raises(PackageError, match="gói bị hỏng"):
        unpack(damaged, tmp_path / "hai")


@pytest.mark.parametrize(
    ("files", "text"),
    [
        ({"ui/index.html": b"x"}, "không có file saigonos-app.json"),
        (inside("a", FILES) | inside("b", FILES), "nhiều ứng dụng"),
        ({"a/b/saigonos-app.json": b"{}"}, "không có file saigonos-app.json"),
    ],
    ids=["thieu", "hai-ung-dung", "qua-sau"],
)
def test_package_needs_exactly_one_manifest(tmp_path, files, text):
    with pytest.raises(PackageError, match=text):
        unpack(zip_package(tmp_path / "goi", files), tmp_path / "app")


def test_same_path_twice_is_refused(tmp_path):
    package = tmp_path / "goi"
    with tarfile.open(package, "w:gz") as archive:
        for content in (b"mot", b"hai"):
            info = tarfile.TarInfo("ui/a.js")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))

    with pytest.raises(PackageError, match="trùng đường dẫn"):
        unpack(package, tmp_path / "app")


@pytest.mark.parametrize("pack", [tar_package, zip_package], ids=["tar", "zip"])
def test_unpacked_size_and_file_count_are_limited(tmp_path, monkeypatch, pack):
    package = pack(tmp_path / "goi", FILES | {"ui/lon.bin": bytes(5000)})
    monkeypatch.setattr(packages, "LARGEST_SIZE", 4000)
    with pytest.raises(PackageError, match="sau khi giải nén"):
        unpack(package, tmp_path / "mot")

    monkeypatch.setattr(packages, "LARGEST_FILES", 2)
    with pytest.raises(PackageError, match="Gói ứng dụng có quá"):
        unpack(package, tmp_path / "hai")
