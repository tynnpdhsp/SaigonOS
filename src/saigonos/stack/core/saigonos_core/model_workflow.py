# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from saigonos_core.conditions import Condition, all_sql
from saigonos_core.entities import UNIT, Entity, EntityField
from saigonos_core.expressions import DATE, ZONE, quote
from saigonos_core.model_automations import AutomationPrograms
from saigonos_core.model_columns import CLOCK, quoted
from saigonos_core.model_rights import within
from saigonos_core.workflows import ALL, DUE_AT, STATE, STATE_AT, Action, Doer, State, Workflow

if TYPE_CHECKING:
    from saigonos_core.model_programs import Programs

ACTING = "saigonos.acting"
SYSTEM = "saigonos.system"
EVERYONE = -1
ACT_TAKES = "bigint, text, timestamptz, text, jsonb, text"
LOST = "Không tìm thấy dữ liệu này. Dữ liệu đã bị xóa hoặc tài khoản không được xem."
STALE = "Dữ liệu này vừa được sửa hoặc xóa ở nơi khác. Hãy mở lại trang rồi làm lại."
NO_ACTION = "Không có hành động này trong quy trình."
PASSED = "% đang ở trạng thái % nên không còn chọn được %. Hãy mở lại trang."
NOT_YOURS = "Bạn không được chọn % cho dữ liệu này."
NOT_FIT = "Dữ liệu này chưa đạt điều kiện để chọn %."
NOT_ASKED = "Không điền được trường % khi chọn %."
NEEDS_NOTE = "Hãy nhập ý kiến khi chọn %."
LONG_NOTE = "Ý kiến dài tối đa 2.000 ký tự."
NO_HANDOVER = "Bước này không cho chuyển người xử lý."
NOT_WAITING = "Dữ liệu này không chờ bạn xử lý nên bạn không chuyển được cho người khác."
SAME_PERSON = "Hãy chọn người khác, không phải bạn hay người tạo dữ liệu này."
ALREADY = "Người này đã nằm trong số người đang phải xử lý."
HANDED = "Chuyển cho %s xử lý"
# Chi tiết lỗi của PostgreSQL ghi cả dòng, gồm các trường mà người bấm không được xem
QUIETLY = """BEGIN
        {}
        EXCEPTION WHEN integrity_constraint_violation THEN
            RAISE EXCEPTION USING ERRCODE = SQLSTATE, MESSAGE = SQLERRM;
        END;"""
MISSING = 'null value in column "{field}" of relation "{table}" violates not-null constraint'


def texts(values: list[str]) -> str:
    return f"ARRAY[{', '.join(map(quote, values))}]::text[]"


def votes_needed(action: Action) -> int:
    return EVERYONE if action.votes == ALL else (action.votes or 0)


class FlowPrograms:
    def __init__(self, programs: Programs, entity: Entity, flow: Workflow) -> None:
        self.programs = programs
        self.entity = entity
        self.flow = flow
        self.table = programs.table(entity)
        self.key = quote(entity.name)

    def called(self, kind: str) -> str:
        return f"{quoted(self.programs.schema)}.{quoted(f'{kind}_{self.entity.name}')}"

    def column(self, row: str) -> Callable[[str], str]:
        def column(path: str) -> str:
            link, _, inner = path.partition(".")
            if not inner:
                return f"{row}.{quoted(link)}"
            target = self.programs.table(self.programs.model.target(self.entity, link))
            return (
                f"(SELECT target.{quoted(inner)} FROM {target} AS target "
                f"WHERE target.id = {row}.{quoted(link)})"
            )

        return column

    def met(self, conditions: list[Condition], row: str) -> str:
        subject = self.programs.model.subject
        return all_sql(conditions, lambda name: subject(self.entity, name), self.column(row))

    def reached(self, doer: Doer, action: Action, row: str, pressing: bool) -> str:
        if doer.own:
            return f"hat.id = {row}.owner"
        if doer.person is not None:
            field = self.entity.field(doer.person)
            column = f"{row}.{quoted(doer.person)}"
            found = f"hat.id = ANY ({column})" if field and field.many else f"hat.id = {column}"
        else:
            found = f"hat.roles && {texts(doer.roles)}"
            if doer.unit:
                found += f" AND hat.unit = {row}.{UNIT}"
        if not action.owner_too:
            found += f" AND hat.id IS DISTINCT FROM {row}.owner"
            # Người tạo dòng cũng không duyệt được bằng quyền mà người khác ủy cho
            found += f" AND core.uid() IS DISTINCT FROM {row}.owner" if pressing else ""
        return f"({found})"

    def who(self, action: Action, row: str, pressing: bool = True) -> str:
        found = " OR ".join(self.reached(doer, action, row, pressing) for doer in action.by)
        return f"({found})" if len(action.by) > 1 else found

    @property
    def pressed(self) -> list[Action]:
        return [action for action in self.flow.actions if action.by]

    def label(self, row: str) -> str:
        return self.programs.label(self.entity, row)

    def seeing(self, row: str = "") -> str:
        table = row.removesuffix(".") or quoted(self.entity.name)
        groups: dict[str, list[str]] = {}
        for action in self.pressed:
            groups.setdefault(self.who(action, table), []).extend(action.start)
        kept = [
            f"({within(list(dict.fromkeys(states)), table)} AND {who})"
            for who, states in groups.items()
        ]
        here = f"(hat.row_id = {table}.id AND hat.state_at = {table}.{STATE_AT})"
        return (
            f"EXISTS (SELECT FROM core.hats({self.key}) AS hat "
            f"WHERE (hat.row_id IS NULL OR {here}) AND ({' OR '.join(kept)})) "
            f"OR {row}id IN (SELECT core.acted({self.key}))"
        )

    def of(self) -> dict[str, tuple[str, ...]]:
        return {
            "moves": self.moves(),
            "doers": self.doers(),
            "entered": self.entered(),
            "act": self.act(),
            "turns": self.turns(),
            "waiting": self.waiting(),
            "waiting_for": self.waiting_for(),
            "waited": self.waited_for(),
            "steps": self.steps(),
            "pass": self.passing(),
            "flow": self.following(),
            **({"go": self.going()} if self.automatic() else {}),
            **({"due": self.due()} if any(state.deadline for state in self.flow.states) else {}),
        }

    def function(
        self, kind: str, takes: str, returns: str, body: str, language: str = "sql STABLE"
    ) -> str:
        return (
            f"CREATE FUNCTION {self.called(kind)}({takes}) RETURNS {returns}\n"
            f"LANGUAGE {language} SECURITY DEFINER\nSET search_path = ''\n"
            f"AS $program$\n{body}\n$program$"
        )

    def granted(self, kind: str, takes: str) -> str:
        user = quoted(f"{self.programs.schema}_user")
        return f"GRANT EXECUTE ON FUNCTION {self.called(kind)}({takes}) TO {user}"

    # Người đã bỏ phiếu còn đổi ý được nhưng không bị tính là đang chờ nữa
    def aside(self, action: Action) -> str:
        polled = any(
            other.votes is not None and set(other.start) & set(action.start)
            for other in self.pressed
        )
        if action.side or not polled:
            return str(action.side).lower()
        return f"core.voted({self.key}, row.id, row.{STATE_AT}, NULL, hat.id)"

    def possible(self, source: str, columns: str, extra: str = "") -> str:
        parts = []
        for place, action in enumerate(self.pressed):
            limits = [
                "row.id = item",
                within(action.start, "row"),
                self.who(action, "row", pressing=bool(extra)),
                extra,
            ]
            if action.votes is not None:
                voted = f"{self.key}, row.id, row.{STATE_AT}, {quote(action.name)}, hat.id"
                limits.append(f"NOT core.voted({voted})")
            shown = columns.format(
                name=quote(action.name),
                fits=self.met(action.when, "row"),
                side=self.aside(action),
                place=place,
            )
            where = "\n        AND ".join(filter(None, limits))
            parts.append(
                f"    SELECT {shown}\n    FROM {self.table} AS row CROSS JOIN {source} AS hat\n"
                f"    WHERE {where}"
            )
        return "\n    UNION ALL\n".join(parts).replace(ZONE, CLOCK)

    def moves(self) -> tuple[str, ...]:
        handed = f"core.handed_to({self.key}, row.id, row.{STATE_AT}, hat.id) IS NULL"
        here = f"(hat.row_id IS NULL OR (hat.row_id = row.id AND hat.state_at = row.{STATE_AT}))"
        free = f"{here} AND (hat.row_id IS NOT NULL OR {handed})"
        body = self.possible(
            f"core.hats({self.key})", "{name}, hat.id, {fits}, {side}, {place}", free
        )
        columns = "TABLE (action text, person text, fits boolean, side boolean, place integer)"
        return (self.function("moves", "item bigint", columns, body),)

    def doers(self) -> tuple[str, ...]:
        handed = f"core.handed_to({self.key}, row.id, row.{STATE_AT}, hat.id)"
        body = self.possible(
            "core.crew()", f"{{name}}, hat.id, coalesce({handed}, hat.id), {{fits}}, {{side}}"
        )
        columns = "TABLE (action text, person text, acting text, fits boolean, side boolean)"
        return (self.function("doers", "item bigint", columns, body),)

    def waited(self, item: str) -> str:
        return (
            f"ARRAY(SELECT DISTINCT doers.acting FROM {self.called('doers')}({item}) AS doers "
            "WHERE doers.fits AND NOT doers.side)"
        )

    def titles(self, row: str) -> str:
        cases = " ".join(
            f"WHEN {quote(state.name)} THEN {quote(state.title)}" for state in self.flow.states
        )
        return f"CASE {row}.{STATE} {cases} END"

    def entered(self) -> tuple[str, ...]:
        body = (
            "    SELECT core.tell_state("
            f"{self.key}, row.id, {quote(self.entity.title)}, {self.label('row')}, row.owner, "
            f"row.owner_name, {self.titles('row')}, row.{STATE_AT}, row.{DUE_AT}, "
            f"{self.waited('row.id')}, note)\n"
            f"    FROM {self.table} AS row WHERE row.id = item"
        )
        name = f"{self.entity.name}_started"
        started = (
            f"CREATE OR REPLACE FUNCTION {quoted(name)}() RETURNS trigger\n"
            "LANGUAGE plpgsql SECURITY DEFINER\nSET search_path = ''\nAS $program$\nBEGIN\n"
            f"    IF session_user <> {quote(self.programs.schema)} "
            f"AND NOT ({self.programs.restoring(self.entity)}) AND core.few_started() THEN\n"
            f"        PERFORM {self.called('entered')}(NEW.id, NULL);\n    END IF;\n"
            "    RETURN NULL;\nEND\n$program$"
        )
        trigger = (
            f"CREATE CONSTRAINT TRIGGER started AFTER INSERT ON {quoted(self.entity.name)} "
            f"DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION {quoted(name)}()"
        )
        takes = "item bigint, note text"
        return (self.function("entered", takes, "void", body, "sql VOLATILE"), started, trigger)

    def known_actions(self) -> str:
        rows = []
        for action in self.pressed:
            target = self.flow.state(action.to)
            values = [
                quote(action.name),
                quote(action.title),
                texts(action.start),
                quote(action.to),
                quote(target.title if target else action.to),
                texts(action.fields),
                texts(action.asked),
                quote(action.note),
                str(votes_needed(action)),
            ]
            rows.append(f"({', '.join(values)})")
        return ",\n        ".join(rows)

    def filled(self) -> list[EntityField]:
        names = dict.fromkeys(name for action in self.pressed for name in action.asked)
        return [field for name in names if (field := self.entity.field(name)) is not None]

    def needed(self, field: EntityField) -> str:
        shown = f" AND ({self.met(field.show_when, 'fresh')})" if field.show_when else ""
        message = MISSING.format(field=field.name, table=self.entity.name)
        return (
            f"    IF {quote(field.name)} = ANY (wanted.fields) AND fresh.{quoted(field.name)} "
            f"IS NULL{shown} THEN\n"
            "        RAISE EXCEPTION USING ERRCODE = 'not_null_violation', "
            f"MESSAGE = {quote(message)}, COLUMN = {quote(field.name)}, "
            f"TABLE = {self.key}, SCHEMA = {quote(self.programs.schema)};\n"
            "    END IF;\n"
        )

    def act(self) -> tuple[str, ...]:
        fields = self.filled()
        given = "".join(
            f",\n            {quoted(field.name)} = CASE WHEN data ? {quote(field.name)} "
            f"THEN given.{quoted(field.name)} ELSE row.{quoted(field.name)} END"
            for field in fields
        )
        zone = f"    {ZONE} text := {CLOCK};\n" if any(field.show_when for field in fields) else ""
        moved = f"""UPDATE {self.table} AS row SET
            {STATE} = CASE WHEN moving THEN wanted.target ELSE row.{STATE} END,
            {STATE_AT} = CASE WHEN moving
                THEN greatest(clock_timestamp(), row.{STATE_AT} + interval '1 microsecond')
                ELSE row.{STATE_AT} END{given}
        WHERE row.id = item RETURNING * INTO fresh;"""
        if self.entity.masked:
            moved = QUIETLY.format(moved)
        body = f"""#variable_conflict use_variable
DECLARE
{zone}    old {self.table};
    fresh {self.table};
    given {self.table};
    wanted record;
    turn record;
    voters text[];
    moving boolean;
    said text := nullif(btrim(note), '');
    extra text;
BEGIN
    PERFORM core.wait_turn();
    SELECT * INTO old FROM {self.table} AS row WHERE row.id = item FOR UPDATE;
    IF NOT FOUND OR NOT {self.called("seen")}(item) THEN
        RAISE EXCEPTION '%', {quote(LOST)} USING ERRCODE = 'PT404';
    END IF;
    SELECT * INTO wanted FROM (VALUES
        {self.known_actions()}
    ) AS known (name, title, start, target, target_title, fields, asked, note, votes)
    WHERE known.name = action;
    IF NOT FOUND THEN
        RAISE EXCEPTION '%', {quote(NO_ACTION)} USING ERRCODE = 'PT404';
    END IF;
    IF old.{STATE} <> ALL (wanted.start) THEN
        RAISE EXCEPTION {quote(PASSED)}, {self.label("old")}, {self.titles("old")}, wanted.title
            USING ERRCODE = 'PT409';
    END IF;
    IF seen IS DISTINCT FROM old.updated_at THEN
        RAISE EXCEPTION '%', {quote(STALE)} USING ERRCODE = 'PT409';
    END IF;
    SELECT moves.person, moves.fits INTO turn FROM {self.called("moves")}(item) AS moves
    WHERE moves.action = wanted.name AND (person IS NULL OR moves.person = person)
    ORDER BY moves.fits DESC, moves.person = core.uid() DESC, moves.person LIMIT 1;
    IF NOT FOUND THEN
        RAISE EXCEPTION {quote(NOT_YOURS)}, wanted.title USING ERRCODE = 'PT403';
    ELSIF NOT turn.fits THEN
        RAISE EXCEPTION {quote(NOT_FIT)}, wanted.title USING ERRCODE = 'PT422';
    END IF;
    SELECT key INTO extra FROM jsonb_object_keys(coalesce(data, '{{}}')) AS key
    WHERE key <> ALL (wanted.asked) LIMIT 1;
    IF FOUND THEN
        RAISE EXCEPTION {quote(NOT_ASKED)}, extra, wanted.title USING ERRCODE = 'PT422';
    ELSIF wanted.note = 'required' AND said IS NULL THEN
        RAISE EXCEPTION {quote(NEEDS_NOTE)}, wanted.title USING ERRCODE = 'PT422';
    ELSIF length(said) > 2000 THEN
        RAISE EXCEPTION '%', {quote(LONG_NOTE)} USING ERRCODE = 'PT422';
    ELSIF wanted.note = 'none' THEN
        said := NULL;
    END IF;
    voters := core.voters({self.key}, item, old.{STATE_AT}, wanted.name) || turn.person;
    moving := CASE
        WHEN wanted.votes = {EVERYONE} THEN NOT EXISTS (
            SELECT FROM {self.called("doers")}(item) AS doers
            WHERE doers.action = wanted.name AND doers.person <> ALL (voters)
        )
        ELSE cardinality(voters) >= wanted.votes
    END;
    given := pg_catalog.jsonb_populate_record(NULL::{self.table}, coalesce(data, '{{}}'));
    fresh := old;
    IF moving OR cardinality(wanted.asked) > 0 THEN
        SET LOCAL {ACTING} = 'on';
        {moved}
        SET LOCAL {ACTING} = '';
    END IF;
{"".join(self.needed(field) for field in fields)}    PERFORM core.record_step(
        {self.key}, item, old.{STATE_AT}, wanted.name, wanted.title, old.{STATE},
        {self.titles("old")}, CASE WHEN moving THEN wanted.target END,
        CASE WHEN moving THEN wanted.target_title END, nullif(turn.person, core.uid()), said
    );
    IF moving THEN
        PERFORM {self.called("entered")}(item, said);
    END IF;
    SET CONSTRAINTS ALL IMMEDIATE;
    RETURN jsonb_build_object('state', fresh.{STATE}, 'moved', moving);
END"""
        takes = (
            "item bigint, action text, seen timestamptz, note text DEFAULT NULL, "
            "data jsonb DEFAULT NULL, person text DEFAULT NULL"
        )
        made = self.function("act", takes, "jsonb", body, "plpgsql VOLATILE")
        return made, self.granted("act", ACT_TAKES)

    def turns(self) -> tuple[str, ...]:
        voted = [action for action in self.pressed if action.votes is not None]
        rows = ", ".join(
            f"({quote(action.name)}, {texts(action.start)}, {votes_needed(action)}, {place})"
            for place, action in enumerate(voted)
        )
        votes = "'[]'::jsonb"
        if voted:
            voters = f"core.voters({self.key}, row.id, row.{STATE_AT}, known.name)"
            waiting = (
                f"(SELECT count(*) FROM {self.called('doers')}(row.id) AS doers "
                "WHERE doers.action = known.name)"
            )
            votes = (
                "(SELECT coalesce(jsonb_agg(jsonb_build_object('action', known.name, 'needed', "
                f"CASE WHEN known.votes = {EVERYONE} THEN cardinality(voters.ids) + {waiting} "
                f"ELSE known.votes END, 'able', cardinality(voters.ids) + {waiting}, 'done', "
                "to_jsonb(ARRAY(SELECT names.full_name FROM core.names_of(voters.ids) AS names))) "
                f"ORDER BY known.place), '[]') FROM (VALUES {rows}) "
                "AS known (name, start, votes, place) "
                f"CROSS JOIN LATERAL (SELECT {voters} AS ids) AS voters "
                f"WHERE row.{STATE} = ANY (known.start))"
            )
        handing = [state.name for state in self.flow.states if state.handover]
        handed = "false"
        if handing:
            handed = (
                f"{within(handing, 'row')} AND EXISTS (SELECT FROM {self.called('moves')}(row.id) "
                "AS moves WHERE NOT moves.side AND moves.fits)"
            )
        body = (
            "    SELECT jsonb_build_object(\n"
            "        'actions', (SELECT coalesce(jsonb_agg(jsonb_build_object("
            "'name', moves.action, 'person', nullif(moves.person, core.uid()), "
            "'person_name', (SELECT names.full_name "
            "FROM core.names_of(ARRAY[nullif(moves.person, core.uid())]) AS names)) "
            "ORDER BY moves.place, moves.person = core.uid() DESC, moves.person), '[]') "
            f"FROM {self.called('moves')}(row.id) AS moves WHERE moves.fits),\n"
            "        'mine', EXISTS (SELECT FROM "
            f"{self.called('moves')}(row.id) AS moves WHERE moves.fits AND NOT moves.side),\n"
            "        'waiting', to_jsonb(ARRAY(SELECT names.full_name "
            f"FROM core.names_of({self.waited('row.id')}) AS names)),\n"
            f"        'votes', {votes},\n        'may_pass', {handed}\n    )\n"
            f"    FROM {self.table} AS row WHERE row.id = item AND {self.called('seen')}(item)"
        )
        made = self.function("turns", "item bigint", "jsonb", body)
        return made, self.granted("turns", "bigint")

    def waiting(self) -> tuple[str, ...]:
        busy = list(
            dict.fromkeys(
                state for action in self.pressed if not action.side for state in action.start
            )
        )
        body = (
            f"    SELECT row.* FROM {self.programs.source(self.entity)} AS row\n"
            f"    WHERE {within(busy, 'row') if busy else 'false'} AND EXISTS (\n"
            f"        SELECT FROM {self.called('moves')}(row.id) AS moves "
            "WHERE moves.fits AND NOT moves.side\n    )"
        )
        made = self.function("waiting", "", f"SETOF {self.programs.source(self.entity)}", body)
        return made, self.granted("waiting", "")

    def waiting_for(self) -> tuple[str, ...]:
        name = f"{quoted(self.programs.schema)}.waiting_for"
        user = quoted(f"{self.programs.schema}_user")
        text = (
            f"CREATE FUNCTION {name}({self.table}) RETURNS text\nLANGUAGE sql STABLE "
            "SECURITY DEFINER COST 1000\nSET search_path = ''\nAS $program$\n"
            f"    SELECT core.listed_names({self.waited('$1.id')})\n$program$"
        )
        return text, f"GRANT EXECUTE ON FUNCTION {name}({self.table}) TO {user}"

    def waited_for(self) -> tuple[str, ...]:
        body = (
            f"    SELECT row.id, core.listed_names({self.waited('row.id')})\n"
            f"    FROM {self.table} AS row\n"
            f"    WHERE row.id = ANY (items) AND {self.called('seen')}(row.id)"
        )
        made = self.function("waited", "items bigint[]", "TABLE (id bigint, names text)", body)
        return made, self.granted("waited", "bigint[]")

    def steps(self) -> tuple[str, ...]:
        columns = (
            "TABLE (at timestamptz, title text, from_title text, to_state text, to_title text, "
            "actor text, on_behalf text, note text)"
        )
        body = f"    SELECT * FROM core.steps_of({self.key}, item)"
        return self.function("steps", "item bigint", columns, body), self.granted("steps", "bigint")

    def passing(self) -> tuple[str, ...]:
        handing = [state.name for state in self.flow.states if state.handover]
        body = f"""#variable_conflict use_variable
DECLARE
    old {self.table};
    said text := nullif(btrim(note), '');
    giver text;
    receiver text;
BEGIN
    PERFORM core.wait_turn();
    SELECT * INTO old FROM {self.table} AS row WHERE row.id = item FOR UPDATE;
    IF NOT FOUND OR NOT {self.called("seen")}(item) THEN
        RAISE EXCEPTION '%', {quote(LOST)} USING ERRCODE = 'PT404';
    ELSIF old.{STATE} <> ALL ({texts(handing)}) THEN
        RAISE EXCEPTION '%', {quote(NO_HANDOVER)} USING ERRCODE = 'PT409';
    END IF;
    SELECT moves.person INTO giver FROM {self.called("moves")}(item) AS moves
    WHERE moves.fits AND NOT moves.side ORDER BY moves.person = core.uid() DESC LIMIT 1;
    IF giver IS NULL THEN
        RAISE EXCEPTION '%', {quote(NOT_WAITING)} USING ERRCODE = 'PT403';
    ELSIF person IS NULL OR person IN (core.uid(), giver, old.owner) THEN
        RAISE EXCEPTION '%', {quote(SAME_PERSON)} USING ERRCODE = 'PT422';
    ELSIF person = ANY ({self.waited("item")}) THEN
        RAISE EXCEPTION '%', {quote(ALREADY)} USING ERRCODE = 'PT422';
    END IF;
    receiver := core.hand_over({self.key}, item, old.{STATE_AT}, giver, person, said);
    PERFORM core.record_step(
        {self.key}, item, old.{STATE_AT}, NULL, format({quote(HANDED)}, receiver), old.{STATE},
        {self.titles("old")}, NULL, NULL, nullif(giver, core.uid()), said
    );
    PERFORM core.tell_handed(
        {self.key}, item, {quote(self.entity.title)}, {self.label("old")}, old.owner_name,
        {self.titles("old")}, old.{STATE_AT}, person, said
    );
END"""
        takes = "item bigint, person text, note text DEFAULT NULL"
        made = self.function("pass", takes, "void", body, "plpgsql VOLATILE")
        return made, self.granted("pass", "bigint, text, text")

    def following(self) -> tuple[str, ...]:
        return (
            f"CREATE TRIGGER flow AFTER INSERT OR UPDATE OR DELETE ON {quoted(self.entity.name)} "
            "FOR EACH ROW EXECUTE FUNCTION core.flow_changed()",
        )

    # Các hành động mà hệ thống tự thực hiện, khi quá hạn hoặc trong một việc tự động
    def automatic(self) -> list[Action]:
        wanted = {state.deadline.then for state in self.flow.states if state.deadline}
        wanted |= {doing.action for item in self.entity.automations for doing in item.do}
        return [action for action in self.flow.actions if action.name in wanted]

    def going(self) -> tuple[str, ...]:
        rows = ",\n        ".join(
            f"({quote(action.name)}, {quote(action.title)}, {texts(action.start)}, "
            f"{quote(action.to)})"
            for action in self.automatic()
        )
        fits = " ".join(
            f"WHEN {quote(action.name)} THEN {self.met(action.when, 'old')}"
            for action in self.automatic()
        )
        body = f"""#variable_conflict use_variable
DECLARE
    {ZONE} text := {CLOCK};
    old {self.table};
    fresh {self.table};
    wanted record;
BEGIN
    SELECT * INTO old FROM {self.table} AS row WHERE row.id = item FOR UPDATE;
    SELECT * INTO wanted FROM (VALUES
        {rows}
    ) AS known (name, title, start, target)
    WHERE known.name = action AND old.{STATE} = ANY (known.start);
    IF NOT FOUND OR NOT (CASE action {fits} END) THEN
        RETURN false;
    END IF;
    SET LOCAL {ACTING} = 'on';
    SET LOCAL {SYSTEM} = 'on';
    UPDATE {self.table} AS row SET {STATE} = wanted.target,
        {STATE_AT} = greatest(clock_timestamp(), row.{STATE_AT} + interval '1 microsecond')
    WHERE row.id = old.id RETURNING * INTO fresh;
    SET LOCAL {ACTING} = '';
    PERFORM core.record_step(
        {self.key}, old.id, old.{STATE_AT}, wanted.name, wanted.title, old.{STATE},
        {self.titles("old")}, fresh.{STATE}, {self.titles("fresh")}, NULL, NULL
    );
    PERFORM {self.called("entered")}(old.id, NULL);
    SET LOCAL {SYSTEM} = '';
    RETURN true;
END"""
        takes = "item bigint, action text"
        return (self.function("go", takes, "boolean", body, "plpgsql VOLATILE"),)

    def when_late(self) -> str:
        automatic = AutomationPrograms(self.programs, self.entity).late("old")
        moved = [
            f"WHEN {quote(state.name)} THEN {quote(state.deadline.then)}"
            for state in self.flow.states
            if state.deadline and state.deadline.then
        ]
        if moved:
            automatic += (
                f"PERFORM {self.called('go')}(old.id, CASE old.{STATE} {' '.join(moved)} END);\n"
            )
        if not automatic:
            return ""
        return f"    IF old.{DUE_AT} <= now() + interval '1 minute' THEN\n{automatic}    END IF;\n"

    # Timer của Operaton gọi hàm này lúc cần nhắc và lúc hết hạn
    def due(self) -> tuple[str, ...]:
        body = f"""#variable_conflict use_variable
DECLARE
    {ZONE} text := {CLOCK};
    old {self.table};
BEGIN
    PERFORM core.wait_turn();
    SELECT * INTO old FROM {self.table} AS row WHERE row.id = (vars ->> 'row')::bigint FOR UPDATE;
    IF NOT FOUND OR core.step_key(old.{STATE_AT}) IS DISTINCT FROM vars ->> 'step'
        OR old.{DUE_AT} IS NULL THEN
        RETURN NULL;
    END IF;
    PERFORM core.tell_due(
        {self.key}, old.id, {quote(self.entity.title)}, {self.label("old")}, old.owner,
        old.owner_name, {self.titles("old")}, old.{STATE_AT}, old.{DUE_AT}, {self.waited("old.id")}
    );
{self.when_late()}    SET CONSTRAINTS ALL IMMEDIATE;
    RETURN NULL;
END"""
        made = self.function("due", "vars jsonb", "jsonb", body, "plpgsql VOLATILE")
        return made, f"GRANT EXECUTE ON FUNCTION {self.called('due')}(jsonb) TO workflow"

    def due_of(self, state: State) -> str | None:
        deadline = state.deadline
        if deadline is None:
            return None
        if deadline.field is None:
            return f"core.due_after(NEW.{STATE_AT}, {deadline.after}, {quote(deadline.unit)})"
        field = self.entity.field(deadline.field)
        column = f"NEW.{quoted(deadline.field)}"
        dated = field is not None and self.programs.model.kind(self.entity, field) == DATE
        return f"core.end_of_day({column})" if dated else column

    def timing(self) -> str:
        cases = [
            f"WHEN {quote(state.name)} THEN {due}"
            for state in self.flow.states
            if (due := self.due_of(state)) is not None
        ]
        fields = [state.deadline.field for state in self.flow.states if state.deadline]
        columns = [STATE_AT, *(quoted(name) for name in dict.fromkeys(fields) if name)]
        new, old = (", ".join(f"{row}.{name}" for name in columns) for row in ("NEW", "OLD"))
        due = f"CASE NEW.{STATE} {' '.join(cases)} END" if cases else "NULL"
        return (
            f"IF TG_OP = 'INSERT' OR ROW({new}) IS DISTINCT FROM ROW({old}) THEN\n"
            f"    NEW.{DUE_AT} := {due};\nEND IF;\n"
        )
