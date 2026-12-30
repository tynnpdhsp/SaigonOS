# SPDX-License-Identifier: Apache-2.0
import fcntl
import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from saigonos_core.manifest import MANIFEST, Manifest

LOCK_FILE = ".lock"


@contextmanager
def locked(apps: Path, waiting: Callable[[], None]) -> Iterator[None]:
    with (apps / LOCK_FILE).open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            waiting()
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def move_app(source: Path, target: Path, manifest: Manifest) -> None:
    target.mkdir(mode=0o755)
    (source / MANIFEST).rename(target / MANIFEST)
    parts = (manifest.database, manifest.processes, manifest.ui, manifest.data, manifest.logo)
    for value in parts:
        if value is None or (target / value).exists():
            continue
        relative = value.rstrip("/")
        (target / relative).parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        (source / relative).rename(target / relative)


def put_in_place(source: Path, apps: Path, manifest: Manifest) -> None:
    name = manifest.name
    target, new, old = apps / name, apps / f".{name}.new", apps / f".{name}.old"
    if old.exists():
        if target.exists():
            shutil.rmtree(target)
        old.rename(target)
    if new.exists():
        shutil.rmtree(new)
    try:
        move_app(source, new, manifest)
    except BaseException:
        shutil.rmtree(new, ignore_errors=True)
        raise
    if target.exists():
        target.rename(old)
    new.rename(target)


def keep_new(apps: Path, name: str) -> None:
    old = apps / f".{name}.old"
    if old.exists():
        shutil.rmtree(old)


def restore_old(apps: Path, name: str) -> None:
    target, old = apps / name, apps / f".{name}.old"
    shutil.rmtree(target)
    if old.exists():
        old.rename(target)


def remove_copy(apps: Path, name: str) -> None:
    for folder in (apps / name, apps / f".{name}.new", apps / f".{name}.old"):
        if folder.is_dir() and not folder.is_symlink():
            shutil.rmtree(folder)
