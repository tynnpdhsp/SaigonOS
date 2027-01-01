# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING

from saigonos_core.automations import PLACE, Automation, Doing, Given, Receiver
from saigonos_core.conditions import all_sql
from saigonos_core.entities import UNIT, Entity, EntityField
from saigonos_core.expressions import (
    DATETIME,
    NAMED,
    NUMBER,
    SHOWN,
    TEXT,
    ZONE,
    formula_sql,
    quote,
    read_formula,
)
from saigonos_core.model_columns import CLOCK, column_type, literal, name_column, quoted
from saigonos_core.modeling import Operands
from saigonos_core.workflows import STATE, STATE_AT

if TYPE_CHECKING:
    from saigonos_core.model_programs import Programs

Column = Callable[[str], str]


def called(entity: Entity, automation: Automation) -> str:
    return f"{entity.name}_{automation.name}"


def kind_of(stage: int) -> str:
    return f"run{stage}" if stage else "run"


def fragments(text: str) -> Iterator[tuple[str, bool]]:
    at = 0
    for found in PLACE.finditer(text):
        yield text[at : found.start()], False
        yield found[1], True
        at = found.end()
    yield text[at:], False


class AutomationPrograms:
    def __init__(self, programs: Programs, entity: Entity) -> None:
        self.programs = programs
        self.model = programs.model
        self.entity = entity
        self.table = programs.table(entity)
        self.key = quote(entity.name)

    def name(self, kind: str, automation: Automation | None = None) -> str:
        tail = self.entity.name if automation is None else called(self.entity, automation)
        return f"{quoted(self.programs.schema)}.{quoted(f'{kind}_{tail}')}"

    def column(self, row: str) -> Column:
        def column(path: str) -> str:
            link, _, inner = path.partition(".")
            if not inner:
                return f"{row}.{quoted(link)}"
            target = self.programs.table(self.model.target(self.entity, link))
            return (
                f"(SELECT target.{quoted(inner)} FROM {target} AS target "
                f"WHERE target.id = {row}.{quoted(link)})"
            )

        return column

    def met(self, automation: Automation, row: str) -> str:
        return all_sql(
            automation.when, lambda name: self.model.subject(self.entity, name), self.column(row)
        )

    def of(self) -> dict[str, tuple[str, ...]]:
        found = {}
        for automation in self.entity.automations:
            for stage in self.stages(automation):
                found[f"{kind_of(stage)}.{automation.name}"] = self.run(automation, stage)
            if automation.timed and not automation.on.once:
                found[f"rows.{automation.name}"] = self.rows(automation)
        if any(item.on.event in ("create", "change", "state") for item in self.entity.automations):
            found["automated"] = self.triggered()
        return found

    def shown(self, path: str, row: str) -> str:
        found = self.model.place(self.entity, path)
        if found is None:
            return "NULL"
        owner, field = found
        column = self.column(row)(path)
        kind = self.model.kind(owner, field)
        if field.type == "person":
            return self.column(row)(f"{path}{NAMED}")
        if field.type == "reference":
            target = self.model.entities[field.entity or ""]
            label = target.label_field
            text = (
                f"{quote(f'{target.title} số ')} || target.id"
                if label == "id"
                else f"target.{quoted(label)}"
            )
            where = f"target.id = {column}"
            if field.many:
                text = f"string_agg({text}, ', ' ORDER BY array_position({column}, target.id))"
                where = f"target.id = ANY ({column})"
            return f"(SELECT {text} FROM {self.programs.table(target)} AS target WHERE {where})"
        if field.type == "file":
            names = f"FROM jsonb_array_elements({column}) AS file"
            return f"(SELECT string_agg(file ->> 'name', ', ') {names})"
        if field.choices:
            titles = " ".join(
                f"WHEN {quote(choice.value)} THEN {quote(choice.title)}" for choice in field.choices
            )
            if field.type == "multi_choice":
                case = f"CASE value {titles} END"
                return f"(SELECT string_agg({case}, ', ') FROM unnest({column}) AS value)"
            return f"CASE {column} {titles} END"
        if kind == NUMBER:
            text = f"{column}::text" if field.plain else f"core.number_text({column})"
            unit = field.unit or ""
            gap = "" if unit in ("", "%") else " "
            return f"{text} || {quote(gap + unit)}" if unit else text
        return column if kind == TEXT else SHOWN[kind].format(column)

    def text(self, template: str | None, row: str) -> str:
        if not template:
            return "NULL"
        parts = [
            f"coalesce({self.shown(text, row)}, '')" if named else quote(text)
            for text, named in fragments(template)
            if text
        ]
        return f"concat({', '.join(parts)})"

    def people(self, receivers: list[Receiver], row: str) -> tuple[str, str]:
        people, emails = [], []
        for receiver in receivers:
            if receiver.own:
                people.append(f"ARRAY[{row}.owner]")
            elif receiver.email is not None:
                emails.append(f"ARRAY[{row}.{quoted(receiver.email)}]")
            elif receiver.person is not None:
                field = self.entity.field(receiver.person)
                column = f"{row}.{quoted(receiver.person)}"
                people.append(column if field and field.many else f"ARRAY[{column}]")
            else:
                roles = ", ".join(map(quote, receiver.roles))
                where = f"hat.roles && ARRAY[{roles}]::text[]"
                where += f" AND hat.unit = {row}.{UNIT}" if receiver.unit else ""
                people.append(f"ARRAY(SELECT hat.id FROM core.crew() AS hat WHERE {where})")
        return tuple(" || ".join(found) or "ARRAY[]::text[]" for found in (people, emails))

    def value(self, target: Entity, field: EntityField, given: Given, row: str) -> str:
        if given.clear:
            return "NULL"
        if given.row:
            return f"ARRAY[{row}.id]" if field.many else f"{row}.id"
        if given.copied is not None:
            return self.column(row)(given.copied)
        if given.formula is not None:
            formula = read_formula(given.formula, Operands(self.model, self.entity))
            scale = field.scale if self.model.kind(target, field) == NUMBER else None
            return formula_sql(formula, self.column(row), scale)
        return literal(field.model_copy(update={"default": given.value})) or "NULL"

    def values(self, target: Entity, doing: Doing, row: str) -> tuple[list[str], list[str]]:
        names, values = [], []
        for given in doing.values:
            field = target.field(given.field)
            if field is not None:
                names.append(quoted(field.name))
                values.append(self.value(target, field, given, row))
        return names, values

    def setting(self, doing: Doing) -> str:
        link = self.entity.field(doing.link or "")
        target = self.entity if link is None else self.model.entities[link.entity or ""]
        names, values = self.values(target, doing, "row")
        item = "row.id" if link is None else f"row.{quoted(link.name)}"
        columns = ", ".join(f"target.{name}" for name in names)
        made = ", ".join(values)
        many = link is not None and link.many
        touched = f"list.id, run) FROM unnest({item}) AS list (id)" if many else f"{item}, run)"
        found = f"target.id = {f'ANY ({item})' if many else item}"
        body = (
            f"PERFORM core.touch({quote(target.name)}, {touched};\n"
            f"SET LOCAL {self.programs.acting} = 'on';\n"
            f"UPDATE {self.programs.table(target)} AS target\n"
            f"SET ({', '.join(names)}) = ROW({made})\n"
            f"WHERE {found} AND ROW({columns}) IS DISTINCT FROM ROW({made});\n"
            f"SET LOCAL {self.programs.acting} = '';\n"
        )
        if link is None:
            return f"{body}SELECT * INTO row FROM {self.table} AS target WHERE target.id = item;\n"
        return f"IF {item} IS NOT NULL THEN\n{body}END IF;\n"

    def adding(self, doing: Doing, once: bool) -> str:
        target = self.model.entities[doing.table or ""]
        names, values = self.values(target, doing, "row")
        if not once:
            names += ["owner", "owner_name", UNIT]
            values += [
                "coalesce(core.uid(), row.owner)",
                "coalesce(core.full_name(), row.owner_name)",
                f"coalesce(core.unit(), row.{UNIT})",
            ]
        given = f"({', '.join(names)}) VALUES ({', '.join(values)})" if names else "DEFAULT VALUES"
        return (
            f"SET LOCAL {self.programs.acting} = 'on';\n"
            f"INSERT INTO {self.programs.table(target)} {given} RETURNING id INTO made;\n"
            f"SET LOCAL {self.programs.acting} = '';\n"
            f"PERFORM core.touch({quote(target.name)}, made, run);\n"
        )

    def telling(self, doing: Doing, place: int, once: bool) -> str:
        people, emails = self.people(doing.to, "row")
        link = (
            "format('/apps/%s/', core.calling_app())"
            if once
            else f"core.row_link({self.key}, row.id)"
        )
        return (
            f"PERFORM core.tell_people({people}, {emails}, format('auto.%s.{place}', run), "
            f"{self.text(doing.title, 'row')}, {self.text(doing.body, 'row')}, {link}, "
            f"{str(doing.email).lower()}, {str(doing.group).lower()});\n"
        )

    def asking(self, doing: Doing, place: int) -> str:
        column = self.column("row")
        given = ", ".join(
            f"{quote(name)}, jsonb_build_object('value', {column(name)}, "
            f"'text', {self.shown(name, 'row')})"
            for name in doing.places
        )
        return f"PERFORM core.ask_service(run, {place}, jsonb_build_object({given}));\nRETURN;\n"

    def taking(self, doing: Doing) -> str:
        fields = [
            field
            for result in doing.results
            if (field := self.entity.field(result.field)) is not None
        ]
        if not fields:
            return ""
        names = ", ".join(quoted(field.name) for field in fields)
        columns = ", ".join(f"target.{quoted(field.name)}" for field in fields)
        values = ", ".join(
            f"(answer ->> {quote(field.name)})::{column_type(self.model, self.entity, field)}"
            for field in fields
        )
        return (
            f"PERFORM core.touch({self.key}, row.id, run);\n"
            f"SET LOCAL {self.programs.acting} = 'on';\n"
            f"UPDATE {self.table} AS target\nSET ({names}) = ROW({values})\n"
            f"WHERE target.id = row.id AND ROW({columns}) IS DISTINCT FROM ROW({values});\n"
            f"SET LOCAL {self.programs.acting} = '';\n"
            f"SELECT * INTO row FROM {self.table} AS target WHERE target.id = item;\n"
        )

    # Lời gọi service chạy ngoài transaction nên chia việc tự động thành hai đoạn
    def stages(self, automation: Automation) -> list[int]:
        return [0, *(place for place, doing in enumerate(automation.do, 1) if doing.kind == "call")]

    def doing(self, doing: Doing, place: int, once: bool) -> str:
        if doing.kind == "notify":
            return self.telling(doing, place, once)
        if doing.kind == "set":
            return self.setting(doing)
        if doing.kind == "add":
            return self.adding(doing, once)
        if doing.kind == "call":
            return self.asking(doing, place)
        return (
            f"PERFORM core.touch({self.key}, row.id, run);\n"
            f"PERFORM {self.name('go')}(row.id, {quote(doing.action or '')});\n"
            f"SELECT * INTO row FROM {self.table} AS target WHERE target.id = item;\n"
        )

    def run(self, automation: Automation, stage: int) -> tuple[str, ...]:
        once = automation.on.once
        stages = self.stages(automation)
        last = next((place for place in stages if place > stage), len(automation.do))
        steps = self.taking(automation.do[stage - 1]) if stage else ""
        steps += "".join(
            self.doing(doing, place, once)
            for place, doing in enumerate(automation.do, 1)
            if stage < place <= last
        )
        found = (
            ""
            if once
            else f"SELECT * INTO row FROM {self.table} AS target WHERE target.id = item;\n"
            "IF NOT FOUND THEN\n    RETURN;\nEND IF;\n"
        )
        body = (
            "#variable_conflict use_variable\nDECLARE\n"
            f"    {ZONE} text := {CLOCK};\n    row {self.table};\n    made bigint;\n"
            f"BEGIN\n{found}{steps}END"
        )
        answer = ", answer jsonb" if stage else ""
        return (
            f"CREATE FUNCTION {self.name(kind_of(stage), automation)}"
            f"(item bigint, run bigint{answer})\n"
            f"RETURNS void\nLANGUAGE plpgsql SECURITY DEFINER\nSET search_path = ''\n"
            f"AS $program$\n{body}\n$program$",
        )

    def rows(self, automation: Automation) -> tuple[str, ...]:
        where = [self.met(automation, "row")]
        if automation.on.event == "day":
            field = self.entity.field(automation.on.field or "")
            column = f"row.{quoted(automation.on.field or '')}"
            if field is not None and self.model.kind(self.entity, field) == DATETIME:
                column = f"({column} AT TIME ZONE {ZONE})::date"
            where.insert(0, f"{column} = day - ({automation.on.days})")
        text = (
            f"CREATE FUNCTION {self.name('rows', automation)}(day date) RETURNS SETOF bigint\n"
            "LANGUAGE sql STABLE SECURITY DEFINER\nSET search_path = ''\nAS $program$\n"
            f"    SELECT row.id FROM {self.table} AS row\n"
            f"    WHERE {' AND '.join(where)} ORDER BY row.id\n"
            "$program$"
        )
        return (text.replace(ZONE, CLOCK),)

    def asked(self, automation: Automation, key: str) -> str:
        values = f"{self.key}, {quote(automation.name)}, {quote(automation.title)}, item.id, {key}"
        return f"PERFORM core.automate({values});"

    def moment(self, automation: Automation) -> tuple[str, str]:
        on = automation.on
        if on.event == "create":
            return "TG_OP = 'INSERT'", "'create'"
        if on.event == "state":
            states = ", ".join(map(quote, on.states))
            moved = f"NEW.{STATE_AT} IS DISTINCT FROM OLD.{STATE_AT} AND NEW.{STATE} IN ({states})"
            return f"TG_OP = 'UPDATE' AND {moved}", f"'state.' || core.step_key(NEW.{STATE_AT})"
        names = on.fields or [field.name for field in self.entity.fields]
        columns = [
            name
            for wanted in names
            if (field := self.entity.field(wanted)) is not None
            for name in (
                [quoted(wanted)] + ([name_column(field)] if field.type == "person" else [])
            )
        ]
        new, old = (", ".join(f"{side}.{name}" for name in columns) for side in ("NEW", "OLD"))
        changed = f"ROW({new}) IS DISTINCT FROM ROW({old})"
        return f"TG_OP = 'UPDATE' AND {changed}", "'change.' || pg_current_xact_id()"

    def triggered(self) -> tuple[str, ...]:
        checks = ""
        for automation in self.entity.automations:
            if automation.on.event in ("create", "change", "state"):
                asked, key = self.moment(automation)
                checks += (
                    f"IF {asked} THEN\n    IF {self.met(automation, 'item')} THEN\n"
                    f"        {self.asked(automation, key)}\n    END IF;\nEND IF;\n"
                )
        name = f"{self.entity.name}_automated"
        body = (
            f"IF {self.programs.mode} <> '' OR session_user = {quote(self.programs.schema)} "
            f"OR {self.programs.restoring(self.entity)} THEN\n"
            "    RETURN NULL;\nEND IF;\n"
            f"SELECT * INTO item FROM {self.table} AS target WHERE target.id = NEW.id;\n"
            f"IF NOT FOUND THEN\n    RETURN NULL;\nEND IF;\n{checks}RETURN NULL;\n"
        )
        made = (
            f"CREATE CONSTRAINT TRIGGER then_automate AFTER INSERT OR UPDATE "
            f"ON {quoted(self.entity.name)} DEFERRABLE INITIALLY DEFERRED "
            f"FOR EACH ROW EXECUTE FUNCTION {quoted(name)}()"
        )
        return self.programs.routine(name, body, [f"item {self.table}"]), made

    def late(self, row: str) -> str:
        found = ""
        for automation in self.entity.automations:
            if automation.on.event == "late":
                states = ", ".join(map(quote, automation.on.states))
                values = (
                    f"{self.key}, {quote(automation.name)}, {quote(automation.title)}, {row}.id, "
                    f"'late.' || core.step_key({row}.{STATE_AT})"
                )
                found += (
                    f"IF {row}.{STATE} IN ({states}) AND {self.met(automation, row)} THEN\n"
                    f"    PERFORM core.automate({values});\nEND IF;\n"
                )
        return found
