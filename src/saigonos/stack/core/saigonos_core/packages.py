# SPDX-License-Identifier: Apache-2.0
import stat
import tarfile
import zipfile
import zlib
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from typing import BinaryIO, NamedTuple

from saigonos_core.manifest import MANIFEST

GZIP = b"\x1f\x8b"
ZIP = b"PK\x03\x04"
LARGEST_FILES = 20_000
LARGEST_SIZE = 500 * 1024 * 1024
CHUNK_SIZE = 1024 * 1024
JUNK = "__MACOSX"
BROKEN = (OSError, EOFError, tarfile.TarError, zipfile.BadZipFile, zlib.error, RuntimeError)
UNKNOWN_KIND = "Gói ứng dụng phải là file .zip hoặc .tar.gz."
DAMAGED = "Không đọc được gói ứng dụng, gói bị hỏng hoặc có mật khẩu."
TOO_MANY = f"Gói ứng dụng có quá {LARGEST_FILES} file."
TOO_LARGE = f"Gói ứng dụng lớn hơn {LARGEST_SIZE // 1024 // 1024} MB sau khi giải nén."
NO_MANIFEST = f"Gói ứng dụng không có file {MANIFEST}."
MANY_MANIFESTS = "Gói ứng dụng có nhiều ứng dụng. Mỗi gói chỉ chứa một ứng dụng."


class PackageError(Exception):
    pass


class Entry(NamedTuple):
    name: str
    folder: bool
    plain: bool
    source: BinaryIO | None


def tar_entries(package: Path) -> Iterator[Entry]:
    with tarfile.open(package, "r:gz") as archive:
        for item in archive:
            source = archive.extractfile(item) if item.isreg() else None
            yield Entry(item.name, item.isdir(), item.isreg(), source)


def zip_entries(package: Path) -> Iterator[Entry]:
    with zipfile.ZipFile(package) as archive:
        for item in archive.infolist():
            if item.is_dir():
                yield Entry(item.filename, True, False, None)
                continue
            kind = stat.S_IFMT(item.external_attr >> 16)
            if kind not in (0, stat.S_IFREG):
                yield Entry(item.filename, False, False, None)
                continue
            with archive.open(item) as source:
                yield Entry(item.filename, False, True, source)


def entries_of(package: Path) -> Iterator[Entry]:
    with package.open("rb") as file:
        start = file.read(4)
    if start.startswith(GZIP):
        return tar_entries(package)
    if start == ZIP:
        return zip_entries(package)
    raise PackageError(UNKNOWN_KIND)


def target_of(folder: Path, name: str) -> Path | None:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or "\0" in name:
        raise PackageError(f"Gói ứng dụng có đường dẫn không hợp lệ: {name}.")
    if not path.parts or path.parts[0] == JUNK:
        return None
    return folder.joinpath(*path.parts)


def copy_out(source: BinaryIO, target: Path, room: int) -> int:
    size = 0
    with target.open("xb") as output:
        while chunk := source.read(CHUNK_SIZE):
            size += len(chunk)
            if size > room:
                raise PackageError(TOO_LARGE)
            output.write(chunk)
    target.chmod(0o644)
    return size


def root_of(folder: Path) -> Path:
    if (folder / MANIFEST).is_file():
        return folder
    found = [entry for entry in folder.iterdir() if (entry / MANIFEST).is_file()]
    if not found:
        raise PackageError(NO_MANIFEST)
    if len(found) > 1:
        raise PackageError(MANY_MANIFESTS)
    return found[0]


def unpack(package: Path, folder: Path) -> Path:
    folder.mkdir(mode=0o755)
    count, room = 0, LARGEST_SIZE
    try:
        for entry in entries_of(package):
            count += 1
            if count > LARGEST_FILES:
                raise PackageError(TOO_MANY)
            target = target_of(folder, entry.name)
            if target is None:
                continue
            if entry.folder:
                target.mkdir(mode=0o755, parents=True, exist_ok=True)
                continue
            if not entry.plain or entry.source is None:
                raise PackageError(
                    f"Gói ứng dụng chỉ được chứa file và thư mục, {entry.name} là loại khác."
                )
            target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
            room -= copy_out(entry.source, target, room)
    except FileExistsError as error:
        raise PackageError("Gói ứng dụng có hai file trùng đường dẫn.") from error
    except BROKEN as error:
        raise PackageError(DAMAGED) from error
    return root_of(folder)
