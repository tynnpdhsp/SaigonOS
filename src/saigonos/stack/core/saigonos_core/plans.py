# SPDX-License-Identifier: Apache-2.0
import re
from pathlib import Path

from pydantic import BaseModel

from saigonos_core.app_database import (
    AppState,
    Counted,
    SqlFile,
    change_of,
    changed_file,
    sql_files,
)
from saigonos_core.manifest import Manifest
from saigonos_core.starting import fresh_starts

OLDER = "Gói này là phiên bản {version}, cũ hơn phiên bản {installed} đang cài đặt."
NEW_KEY = (
    "Service {name} cần khóa {key}. Hãy thêm khóa vào file .env của máy chủ "
    "rồi chạy lệnh saigonos up."
)

REINSTALLED = "Cài đặt lại ứng dụng đã gỡ, dữ liệu cũ được dùng tiếp."
FIRST_TIME = "Cài đặt mới ứng dụng."
UPDATED = "Đổi từ phiên bản {installed} sang {version}."
FILE_RUN = "Chạy file {name}."
ROLE_ADDED = "Thêm role {name}."


class PlannedRole(BaseModel):
    name: str
    description: str
    new: bool


class Plan(BaseModel):
    name: str | None = None
    title: str | None = None
    version: str | None = None
    installed: str | None = None
    removed: bool = False
    problems: list[str] = []
    warnings: list[str] = []
    roles: list[PlannedRole] = []
    dropped_roles: list[str] = []
    model: list[str] = []
    sql: list[str] = []
    processes: list[str] = []
    ui: bool = False


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version.split("-")[0])[:3])


def process_files(folder: Path, manifest: Manifest) -> list[str]:
    if manifest.processes is None:
        return []
    return sorted(entry.name for entry in (folder / manifest.processes).glob("*.bpmn"))


def plan_of(manifest: Manifest, folder: Path, state: AppState | None) -> Plan:
    files: list[SqlFile] = sql_files(folder, manifest)
    known = state.roles if state else frozenset()
    keys = state.keys if state else frozenset()
    applied = state.applied if state else {}
    change = change_of(manifest, state.model if state else [])
    found = state.counted if state else Counted([], [], [])
    known_tables = {item.entity.name for item in state.model} if state else set()
    starts = fresh_starts(folder, manifest.data, manifest.entities, known_tables)
    plan = Plan(
        name=manifest.name,
        title=manifest.title,
        version=manifest.version,
        installed=state.version if state else None,
        removed=state.removed if state else False,
        problems=[
            changed_file(file.name)
            for file in files
            if applied.get(file.name, file.checksum) != file.checksum
        ]
        + [*(change.problems if change else []), *found.problems],
        roles=[
            PlannedRole(name=role.name, description=role.description, new=role.name not in known)
            for role in manifest.roles
        ],
        dropped_roles=sorted(known - {role.name for role in manifest.roles}),
        model=[
            *(change.lines if change else []),
            *found.lines,
            *(start.line for start in starts),
        ],
        sql=[file.name for file in files if file.name not in applied],
        processes=process_files(folder, manifest),
        ui=manifest.has_pages,
    )
    if plan.installed and version_key(manifest.version) < version_key(plan.installed):
        plan.warnings.append(OLDER.format(version=manifest.version, installed=plan.installed))
    plan.warnings += found.warnings
    plan.warnings += [
        NEW_KEY.format(name=service.name, key=service.key)
        for service in manifest.services
        if service.key is not None and service.key not in keys
    ]
    return plan


def steps_of(plan: Plan) -> list[str]:
    steps = []
    if plan.removed:
        steps.append(REINSTALLED)
    elif plan.installed is None:
        steps.append(FIRST_TIME)
    elif plan.installed != plan.version:
        steps.append(UPDATED.format(installed=plan.installed, version=plan.version))
    steps += plan.model
    steps += [FILE_RUN.format(name=name) for name in plan.sql]
    steps += [ROLE_ADDED.format(name=role.name) for role in plan.roles if role.new]
    return steps
