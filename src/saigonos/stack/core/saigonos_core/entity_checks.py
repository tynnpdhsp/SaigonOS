# SPDX-License-Identifier: Apache-2.0
from collections.abc import Iterable
from typing import Any

from pydantic_core import InitErrorDetails, PydanticCustomError

from saigonos_core.automation_checks import automations_flaws
from saigonos_core.entities import LABELS, Entity
from saigonos_core.modeling import Flaw, model_flaws
from saigonos_core.public_checks import public_flaws
from saigonos_core.screen_checks import home_flaws, menu_flaws, screens_flaws
from saigonos_core.screens import Block, MenuItem
from saigonos_core.viewer_checks import viewers_flaws
from saigonos_core.workflow_checks import workflow_flaws

NO_ROLE = 'Role "{role}" chưa được khai báo trong roles của ứng dụng.'


def problem(
    kind: str, text: str, loc: tuple[str | int, ...], value: Any, **context: Any
) -> InitErrorDetails:
    return InitErrorDetails(type=PydanticCustomError(kind, text, context), loc=loc, input=value)


def repeated(names: Iterable[str]) -> list[tuple[int, str]]:
    seen: set[str] = set()
    found = []
    for index, name in enumerate(names):
        if name in seen:
            found.append((index, name))
        seen.add(name)
    return found


def roles_in(entity: Entity) -> list[tuple[tuple[str | int, ...], str]]:
    found: list[tuple[tuple[str | int, ...], str]] = [
        (("access", place, "roles", position), role)
        for place, rule in enumerate(entity.access)
        for position, role in enumerate(rule.roles)
    ]
    for place, field in enumerate(entity.fields):
        if field.role is not None:
            found.append((("fields", place, "role"), field.role))
        found += [
            (("fields", place, option, position), role)
            for option in ("editors", "viewers")
            for position, role in enumerate(getattr(field, option))
        ]
    for place, action in enumerate(entity.workflow.actions if entity.workflow else []):
        found += [
            (("workflow", "actions", place, "by", index, "roles", position), role)
            for index, doer in enumerate(action.by)
            for position, role in enumerate(doer.roles)
        ]
    found += [
        (("automations", place, "do", step, "to", index, "roles", position), role)
        for place, automation in enumerate(entity.automations)
        for step, doing in enumerate(automation.do)
        for index, receiver in enumerate(doing.to)
        for position, role in enumerate(receiver.roles)
    ]
    found += [
        (("views", place, "roles", position), role)
        for place, view in enumerate(entity.views)
        for position, role in enumerate(view.roles)
    ]
    return found


def named(found: Iterable[Flaw]) -> list[InitErrorDetails]:
    return [
        problem(item.kind, "{problem}", item.path, None, problem=item.message) for item in found
    ]


def entity_errors(entities: list[Entity], roles: set[str] | None) -> list[InitErrorDetails]:
    names = [entity.name for entity in entities]
    errors = [
        problem(
            "duplicate_entity",
            'Thực thể "{name}" được khai báo hai lần.',
            (index, "name"),
            name,
            name=name,
        )
        for index, name in repeated(names)
    ]
    for index, entity in enumerate(entities):
        fields = [field.name for field in entity.fields]
        labels = [field.name for field in entity.fields if field.type in (*LABELS, "formula")]
        errors += [
            problem(
                "duplicate_field",
                'Trường "{name}" được khai báo hai lần.',
                (index, "fields", place, "name"),
                name,
                name=name,
            )
            for place, name in repeated(fields)
        ]
        if entity.label is not None and entity.label not in labels:
            errors.append(
                problem(
                    "entity_label",
                    'Thực thể không có trường "{name}" kiểu text, long_text, code hoặc formula.',
                    (index, "label"),
                    entity.label,
                    name=entity.label,
                )
            )
        errors += [
            problem(
                "entity_missing",
                'Không có thực thể "{name}" trong entities.',
                (index, "fields", place, "entity"),
                field.entity,
                name=field.entity,
            )
            for place, field in enumerate(entity.fields)
            if field.entity is not None and field.entity not in names
        ]
        errors += [
            problem(
                "entity_itself",
                "Trường trỏ tới chính thực thể của nó phải có tên khác tên thực thể. "
                "Ví dụ: cap_tren.",
                (index, "fields", place, "name"),
                field.name,
            )
            for place, field in enumerate(entity.fields)
            if field.entity == entity.name == field.name
        ]
        errors += [
            problem(
                "entity_role",
                NO_ROLE,
                (index, *path),
                role,
                role=role,
            )
            for path, role in roles_in(entity)
            if roles is not None and role not in roles
        ]
    if errors:
        return errors
    return named(
        [
            *model_flaws(entities),
            *workflow_flaws(entities),
            *automations_flaws(entities),
            *screens_flaws(entities),
            *viewers_flaws(entities),
            *public_flaws(entities),
        ]
    )


def role_flaws(items: list[Block], roles: set[str]) -> Iterable[Flaw]:
    for index, item in enumerate(items):
        for position, role in enumerate(item.roles):
            if role not in roles:
                yield Flaw("screen", (index, "roles", position), NO_ROLE.format(role=role))


def home_errors(
    blocks: list[Block], entities: list[Entity], roles: set[str]
) -> list[InitErrorDetails]:
    return named([*role_flaws(blocks, roles), *home_flaws(blocks, entities)])


def menu_errors(
    items: list[MenuItem], entities: list[Entity], home: bool
) -> list[InitErrorDetails]:
    return named(menu_flaws(items, entities, home))
