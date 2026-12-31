# SPDX-License-Identifier: Apache-2.0
from saigonos_core.entities import UNIT, Entity, EntityAccess
from saigonos_core.expressions import quote
from saigonos_core.model_columns import quoted
from saigonos_core.workflows import STATE


def within(states: list[str], row: str) -> str:
    return f"{row}.{STATE} IN ({', '.join(map(quote, states))})"


def scope(entity: Entity, rule: EntityAccess, row: str) -> str | None:
    if rule.own:
        return f"{row}owner = (SELECT core.uid())"
    if rule.unit:
        return f"{row}{UNIT} = (SELECT core.unit())"
    if rule.person is not None:
        field, column = entity.field(rule.person), f"{row}{quoted(rule.person)}"
        many = field is not None and field.many
        return (
            f"(SELECT core.uid()) = ANY ({column})" if many else f"{column} = (SELECT core.uid())"
        )
    return None


def condition(entity: Entity, right: str, row: str = "") -> str | None:
    found = []
    for rule in entity.access:
        if right not in rule.rights:
            continue
        roles = " OR ".join(f"(SELECT core.has_role({quote(role)}))" for role in rule.roles)
        if len(rule.roles) > 1:
            roles = f"({roles})"
        limit = scope(entity, rule, row)
        found.append(f"({roles} AND {limit})" if limit else roles)
    allowed = " OR ".join(found)
    if allowed and entity.workflow is not None and right in ("update", "delete"):
        open_states = [state.name for state in entity.workflow.states if state.editable]
        if not open_states:
            return None
        table = row.removesuffix(".") or quoted(entity.name)
        allowed = f"{within(open_states, table)} AND ({allowed})"
    return allowed or None
