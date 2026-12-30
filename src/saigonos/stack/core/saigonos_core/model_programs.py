# SPDX-License-Identifier: Apache-2.0
from collections.abc import Callable, Iterable
from typing import NamedTuple

from saigonos_core.conditions import all_sql, names_in
from saigonos_core.entities import PARENT, Entity, EntityField, EntityRule
from saigonos_core.expressions import DATETIME, NUMBER, ZONE, formula_sql, quote
from saigonos_core.model_columns import CLOCK, quoted
from saigonos_core.modeling import Model, source_of

RECALCULATING = "saigonos.recalculating"
MODE = f"coalesce(current_setting('{RECALCULATING}', true), '')"
STOPS = {
    "check": "check_violation",
    "unique": "unique_violation",
    "no_overlap": "exclusion_violation",
}
TAKES = {
    "count": "count(source.id)",
    "sum": "sum({0})",
    "avg": "avg({0})",
    "min": "min({0})",
    "max": "max({0})",
}
MOMENTS = {
    "rollup_insert": "INSERT ON {0} REFERENCING NEW TABLE AS new_rows",
    "rollup_update": "UPDATE ON {0} REFERENCING OLD TABLE AS old_rows NEW TABLE AS new_rows",
    "rollup_delete": "DELETE ON {0} REFERENCING OLD TABLE AS old_rows",
}
TRIGGERS = {
    "turn": ("turn",),
    "compute": ("compute",),
    "settled": ("settled",),
    "rollup": tuple(MOMENTS),
}
SAVE_TAKES = "(bigint, timestamptz, jsonb, jsonb)"
AFTER_START = "{end} phải sau {start}."
NOT_BEFORE_START = "{end} không được trước {start}."

Column = Callable[[str], str]


class Program(NamedTuple):
    create: tuple[str, ...]
    late: bool = False


def rule_name(entity: str, rule: str) -> str:
    return f"{entity}_{rule}_rule"


def removal(entity: str, name: str) -> list[str]:
    kind, _, rule = name.partition(".")
    table, called = quoted(entity), quoted(rule_name(entity, rule))
    if kind == "unique":
        return [f"DROP INDEX IF EXISTS {called}"]
    if kind == "no_overlap":
        return [f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {called}"]
    if kind == "save":
        return [f"DROP FUNCTION IF EXISTS {quoted(f'save_{entity}')}{SAVE_TAKES}"]
    statements = [f"DROP TRIGGER IF EXISTS {item} ON {table}" for item in TRIGGERS[kind]]
    if kind != "turn":
        statements.append(f"DROP FUNCTION IF EXISTS {quoted(f'{entity}_{kind}')}()")
    return statements


def reader(prefix: str) -> Column:
    def column(path: str) -> str:
        link, _, inner = path.partition(".")
        return f"{quoted(f'link_{link}')}.{quoted(inner)}" if inner else f"{prefix}.{quoted(link)}"

    return column


def changed(names: Iterable[str]) -> str:
    columns = list(dict.fromkeys(quoted(name.partition(".")[0]) for name in names))
    new, old = (", ".join(f"{row}.{column}" for column in columns) for row in ("NEW", "OLD"))
    return f"TG_OP = 'INSERT' OR ROW({new}) IS DISTINCT FROM ROW({old})"


def indented(text: str) -> str:
    return "".join(f"    {line}" for line in text.splitlines(keepends=True))


def routine(name: str, body: str, declared: list[str]) -> str:
    if ZONE in body:
        declared = [f"{ZONE} text := {CLOCK}", *declared]
    variables = "".join(f"    {line};\n" for line in dict.fromkeys(declared))
    return (
        f"CREATE OR REPLACE FUNCTION {quoted(name)}() RETURNS trigger\n"
        "LANGUAGE plpgsql SECURITY DEFINER\nSET search_path = ''\nAS $program$\n"
        f"#variable_conflict use_variable\nDECLARE\n{variables}BEGIN\n{indented(body)}END\n"
        "$program$"
    )


def key_of(field: EntityField | None, column: str) -> str:
    kind = field.type if field else "text"
    if kind == "date":
        return f"daterange({column}, {column}, '[]')"
    if kind == "boolean":
        return f"int8range({column}::integer, {column}::integer, '[]')"
    if kind in ("reference", "integer"):
        return f"int8range({column}, {column}, '[]')"
    hashed = f"hashtextextended({column}, 0)"
    return f"int8range({hashed}, {hashed}, '[]')"


class Programs:
    def __init__(self, schema: str, model: Model) -> None:
        self.schema = schema
        self.model = model

    def table(self, entity: Entity) -> str:
        return f"{quoted(self.schema)}.{quoted(entity.name)}"

    def of(self, entity: Entity) -> dict[str, Program]:
        turn = (
            f"CREATE TRIGGER turn BEFORE INSERT OR UPDATE OR DELETE ON {quoted(entity.name)} "
            "FOR EACH STATEMENT EXECUTE FUNCTION core.take_turn()"
        )
        found = {
            "turn": Program((turn,)),
            "compute": self.compute(entity),
            "settled": self.settled(entity),
            "rollup": self.rollup(entity),
            "save": self.saving(entity),
        }
        for rule in entity.rules:
            if rule.kind != "check":
                found[f"{rule.kind}.{rule.name}"] = self.guard(entity, rule)
        return {name: program for name, program in found.items() if program is not None}

    def linked(self, entity: Entity, names: Iterable[str], row: str) -> tuple[list[str], str]:
        wanted: dict[str, list[str]] = {}
        for name in names:
            link, _, inner = name.partition(".")
            if inner and inner not in wanted.setdefault(link, []):
                wanted[link].append(inner)
        declared, body = [], ""
        for link, inner_names in wanted.items():
            target = self.model.target(entity, link)
            shown = ", ".join(f"target.{quoted(name)}" for name in inner_names)
            variable = quoted(f"link_{link}")
            declared.append(f"{variable} record")
            body += (
                f"SELECT {shown} INTO {variable} FROM {self.table(target)} AS target "
                f"WHERE target.id = {row}.{quoted(link)};\n"
            )
        return declared, body

    def met(
        self, entity: Entity, rule: EntityRule, column: Column, part: str, unknown: bool = False
    ) -> str:
        conditions = rule.when if part == "when" else rule.check
        return all_sql(
            conditions, lambda name: self.model.subject(entity, name), column, unknown=unknown
        )

    def stop(self, entity: Entity, rule: EntityRule, broken: str, message: str = "") -> str:
        code = STOPS["check" if message else rule.kind]
        return (
            f"IF {broken} THEN\n"
            f"    RAISE EXCEPTION USING ERRCODE = '{code}', "
            f"MESSAGE = {quote(message or rule.message)}, "
            f"CONSTRAINT = {quote(rule_name(entity.name, rule.name))}, "
            f"TABLE = {quote(entity.name)}, SCHEMA = {quote(self.schema)};\n"
            "END IF;\n"
        )

    def timed(self, entity: Entity, rule: EntityRule) -> bool:
        field = entity.field(rule.start or "")
        return field is not None and self.model.kind(entity, field) == DATETIME

    def span(self, entity: Entity, rule: EntityRule, column: Column) -> str:
        kind, bounds = ("tstzrange", "[)") if self.timed(entity, rule) else ("daterange", "[]")
        made = f"{kind}({column(rule.start or '')}, {column(rule.end or '')}, '{bounds}')"
        return f"(CASE WHEN NOT {self.reversed(entity, rule, column)} THEN {made} END)"

    def keys(self, entity: Entity, rule: EntityRule, column: Column) -> list[str]:
        if rule.kind == "no_overlap":
            return [key_of(entity.field(name), column(name)) for name in rule.fields]
        texts = {field.name for field in entity.fields if field.type == "text"}
        return [f"md5({column(name)})" if name in texts else column(name) for name in rule.fields]

    def scope(self, entity: Entity, rule: EntityRule, column: Column) -> str:
        needed = [*rule.fields, *(name for name in (rule.start, rule.end) if name)]
        parts = [self.met(entity, rule, column, "when")] if rule.when else []
        return " AND ".join([*parts, *(f"{column(name)} IS NOT NULL" for name in needed)])

    def reversed(self, entity: Entity, rule: EntityRule, column: Column) -> str:
        sign = "<=" if self.timed(entity, rule) else "<"
        return f"({column(rule.end or '')} {sign} {column(rule.start or '')})"

    def twin(self, entity: Entity, rule: EntityRule, row: str) -> str:
        mine, other = reader(row), reader("other")
        same = [f"other.id <> {row}.id", self.scope(entity, rule, other)]
        pairs = zip(self.keys(entity, rule, other), self.keys(entity, rule, mine), strict=True)
        same += [f"{first} = {second}" for first, second in pairs]
        if rule.kind == "no_overlap":
            same.append(f"{self.span(entity, rule, other)} && {self.span(entity, rule, mine)}")
        return f"EXISTS (SELECT FROM {self.table(entity)} AS other WHERE {' AND '.join(same)})"

    def names(self, rule: EntityRule) -> list[str]:
        ends = [name for name in (rule.start, rule.end) if name]
        return [*names_in([*rule.when, *rule.check]), *rule.fields, *ends]

    def broken(self, entity: Entity, rule: EntityRule, row: str) -> str:
        def column(path: str) -> str:
            link, _, inner = path.partition(".")
            if not inner:
                return f"{row}.{quoted(link)}"
            target = self.table(self.model.target(entity, link))
            return (
                f"(SELECT target.{quoted(inner)} FROM {target} AS target "
                f"WHERE target.id = {row}.{quoted(link)})"
            )

        if rule.kind == "check":
            right = self.met(entity, rule, column, "check", unknown=True)
            return f"{self.met(entity, rule, column, 'when')} AND NOT ({right})"
        broken = f"{self.scope(entity, rule, column)} AND {self.twin(entity, rule, row)}"
        if rule.kind == "unique":
            return broken
        return f"({self.reversed(entity, rule, column)} OR {broken})"

    def checked(self, entity: Entity, rule: EntityRule, row: str) -> tuple[list[str], str]:
        column = reader(row)
        names = self.names(rule)
        declared, body = self.linked(entity, names, row)
        if rule.kind == "check":
            right = self.met(entity, rule, column, "check", unknown=True)
            when = f"{self.met(entity, rule, column, 'when')} AND " if rule.when else ""
            body += self.stop(entity, rule, f"{when}NOT ({right})")
        else:
            if rule.kind == "no_overlap":
                titles = {field.name: field.title for field in entity.fields}
                text = AFTER_START if self.timed(entity, rule) else NOT_BEFORE_START
                text = text.format(start=titles[rule.start or ""], end=titles[rule.end or ""])
                body += self.stop(entity, rule, self.reversed(entity, rule, column), text)
            broken = f"{self.scope(entity, rule, column)} AND {self.twin(entity, rule, row)}"
            body += self.stop(entity, rule, broken)
        return declared, f"IF {changed(names)} THEN\n{indented(body)}END IF;\n"

    def hiding(self, entity: Entity, field: EntityField) -> str:
        column = reader("NEW")
        shown = all_sql(field.show_when, lambda name: self.model.subject(entity, name), column)
        target = column(field.name)
        body = f"IF NOT ({shown}) THEN\n    {target} := NULL;\n"
        if field.required:
            text = f'null value in column "{field.name}" of relation "{entity.name}" violates'
            body += (
                f"ELSIF {target} IS NULL THEN\n"
                "    RAISE EXCEPTION USING ERRCODE = 'not_null_violation', "
                f"MESSAGE = {quote(f'{text} not-null constraint')}, "
                f"COLUMN = {quote(field.name)}, TABLE = {quote(entity.name)}, "
                f"SCHEMA = {quote(self.schema)};\n"
            )
        names = [*names_in(field.show_when), field.name]
        return f"IF {changed(names)} THEN\n{indented(body)}    END IF;\nEND IF;\n"

    def coding(self, entity: Entity, field: EntityField) -> str:
        target = f"NEW.{quoted(field.name)}"
        counter = quote(f"{entity.name}.{field.name}")
        return (
            f"{target} := CASE WHEN TG_OP = 'UPDATE' THEN OLD.{quoted(field.name)} END;\n"
            f"WHILE {target} IS NULL LOOP\n"
            f"    {target} := core.next_code({counter}, {quote(field.pattern or '')}, "
            "NEW.created_at);\n"
            f"    IF EXISTS (SELECT FROM {self.table(entity)} AS other "
            f"WHERE other.{quoted(field.name)} = {target}) THEN\n"
            f"        {target} := NULL;\n"
            "    END IF;\n"
            "END LOOP;\n"
        )

    def formula(self, entity: Entity, field: EntityField) -> str:
        return formula_sql(self.model.formula(entity, field), reader("NEW"), field.scale)

    def computing(self, entity: Entity, field: EntityField) -> tuple[list[str], str]:
        target = quoted(field.name)
        names = self.model.formula(entity, field).names
        declared, links = self.linked(entity, names, "NEW")
        body = f"NEW.{target} := {self.formula(entity, field)};\n"
        if not links:
            return [], body
        asked = f"strpos({MODE}, {quote(f',{entity.name}.{field.name},')}) > 0"
        kept = f"ELSE\n    NEW.{target} := OLD.{target};\nEND IF;\n"
        return declared, f"IF {changed(names)} OR {asked} THEN\n{indented(links + body)}{kept}"

    def compute(self, entity: Entity) -> Program | None:
        rules = [rule for rule in entity.rules if not self.model.settled(entity, rule)]
        declared, body, checks = [], "", ""
        for field in entity.fields:
            if field.type == "code":
                body += self.coding(entity, field)
        hidden = "".join(self.hiding(entity, field) for field in entity.fields if field.show_when)
        if hidden:
            body += f"IF {MODE} = '' THEN\n{indented(hidden)}END IF;\n"
        for field in self.model.order(entity):
            variables, text = self.computing(entity, field)
            declared += variables
            body += text
        for rule in rules:
            variables, text = self.checked(entity, rule, "NEW")
            declared += variables
            checks += text
        if checks:
            body += f"IF {MODE} = '' THEN\n{indented(checks)}END IF;\n"
        if not body:
            return None
        name = f"{entity.name}_compute"
        made = (
            f"CREATE TRIGGER compute BEFORE INSERT OR UPDATE ON {quoted(entity.name)} "
            f"FOR EACH ROW EXECUTE FUNCTION {quoted(name)}()"
        )
        return Program((routine(name, f"{body}RETURN NEW;\n", declared), made))

    def settled(self, entity: Entity) -> Program | None:
        rules = [rule for rule in entity.rules if self.model.settled(entity, rule)]
        if not rules:
            return None
        body = (
            f"IF {MODE} <> '' THEN\n    RETURN NULL;\nEND IF;\n"
            f"SELECT * INTO item FROM {self.table(entity)} AS target WHERE target.id = NEW.id;\n"
            "IF NOT FOUND THEN\n    RETURN NULL;\nEND IF;\n"
        )
        declared = [f"item {self.table(entity)}"]
        for rule in rules:
            variables, text = self.checked(entity, rule, "item")
            declared += variables
            body += text
        name = f"{entity.name}_settled"
        made = (
            f"CREATE CONSTRAINT TRIGGER settled AFTER INSERT OR UPDATE ON {quoted(entity.name)} "
            f"DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {quoted(name)}()"
        )
        return Program((routine(name, f"{body}RETURN NULL;\n", declared), made))

    def taken(self, entity: Entity, field: EntityField) -> str:
        rollup = field.rollup
        if rollup is None:
            raise ValueError(field.name)
        source, column = self.model.entities[rollup.table], reader("source")
        value = TAKES[rollup.take].format(column(rollup.field) if rollup.field else "")
        if rollup.where:
            where = all_sql(rollup.where, lambda name: self.model.subject(source, name), column)
            value += f" FILTER (WHERE {where})"
        if field.scale is not None and self.model.kind(entity, field) == NUMBER:
            value = f"round({value}, {field.scale})"
        return f"coalesce({value}, 0)" if rollup.take == "sum" else value

    def places(self, source: Entity) -> dict[tuple[str, str], list[EntityField]]:
        found: dict[tuple[str, str], list[EntityField]] = {}
        if source.part_of is not None:
            found[source.part_of, PARENT] = []
        for target in self.model.entities.values():
            for field in target.fields:
                if field.rollup is not None and field.rollup.table == source.name:
                    link = source_of(self.model, target, field.rollup)[1]
                    found.setdefault((target.name, link), []).append(field)
        return found

    def rollup(self, source: Entity) -> Program | None:
        places = self.places(source)
        if not places:
            return None
        body = ""
        for (name, link), fields in places.items():
            target, column = self.model.entities[name], quoted(link)
            values = {quoted(field.name): self.taken(target, field) for field in fields}
            wanted = {item: f"fresh.{item}" for item in values}
            if link == PARENT:
                wanted["updated_at"] = "now()"
            new = f"ROW({', '.join(wanted.values())})"
            old = f"ROW({', '.join(f'target.{item}' for item in wanted)})"
            taken = "".join(f", {value} AS {item}" for item, value in values.items())
            body += (
                "wanted := '{}';\n"
                "IF TG_OP <> 'INSERT' THEN\n"
                f"    wanted := ARRAY(SELECT row.{column} FROM old_rows AS row);\n"
                "END IF;\n"
                "IF TG_OP <> 'DELETE' THEN\n"
                f"    wanted := wanted || ARRAY(SELECT row.{column} FROM new_rows AS row);\n"
                "END IF;\n"
                f"UPDATE {self.table(target)} AS target SET ({', '.join(wanted)}) = {new}\n"
                f"FROM (\n    SELECT given.id{taken}\n"
                "    FROM (SELECT DISTINCT unnest(wanted) AS id) AS given\n"
                f"    LEFT JOIN {self.table(source)} AS source ON source.{column} = given.id\n"
                "    GROUP BY given.id\n) AS fresh\n"
                f"WHERE target.id = fresh.id AND {old} IS DISTINCT FROM {new};\n"
            )
        name = f"{source.name}_rollup"
        made = [
            f"CREATE TRIGGER {called} AFTER {moment.format(quoted(source.name))} "
            f"FOR EACH STATEMENT EXECUTE FUNCTION {quoted(name)}()"
            for called, moment in MOMENTS.items()
        ]
        return Program((routine(name, f"{body}RETURN NULL;\n", ["wanted bigint[]"]), *made))

    def saving(self, entity: Entity) -> Program | None:
        parts = ", ".join(quote(part.name) for part in self.model.parts(entity))
        if not parts:
            return None
        name = quoted(f"save_{entity.name}")
        text = (
            f"CREATE FUNCTION {name}(id bigint, seen timestamptz, data jsonb, lines jsonb) "
            "RETURNS bigint\nLANGUAGE sql\nSET search_path = ''\nAS $program$\n"
            f"    SELECT core.save_row({quote(self.table(entity))}, ARRAY[{parts}], "
            "id, seen, data, lines);\n$program$"
        )
        user = quoted(f"{self.schema}_user")
        return Program((text, f"GRANT EXECUTE ON FUNCTION {name}{SAVE_TAKES} TO {user}"))

    def guard(self, entity: Entity, rule: EntityRule) -> Program:
        table, name = quoted(entity.name), quoted(rule_name(entity.name, rule.name))
        keys, scope = self.keys(entity, rule, quoted), self.scope(entity, rule, quoted)
        if rule.kind == "unique":
            text = f"CREATE UNIQUE INDEX {name} ON {table} ({', '.join(keys)}) WHERE {scope}"
            return Program((text,), late=True)
        parts = [f"{key} WITH =" for key in keys]
        parts.append(f"{self.span(entity, rule, quoted)} WITH &&")
        text = (
            f"ALTER TABLE {table} ADD CONSTRAINT {name} "
            f"EXCLUDE USING gist ({', '.join(parts)}) WHERE ({scope})"
        )
        return Program((text,), late=True)

    def refreshed(self, entity: Entity, fields: list[EntityField]) -> str:
        values = []
        for field in fields:
            if field.rollup is not None:
                source, link, _ = source_of(self.model, entity, field.rollup)
                if source is not None:
                    values.append(
                        f"{quoted(field.name)} = (SELECT {self.taken(entity, field)} "
                        f"FROM {quoted(source.name)} AS source "
                        f"WHERE source.{quoted(link)} = target.id)"
                    )
        return f"UPDATE {quoted(entity.name)} AS target SET {', '.join(values)}"
