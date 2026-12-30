-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.work_calendar (
    only_row boolean PRIMARY KEY DEFAULT true CHECK (only_row),
    weekly_off smallint[] NOT NULL DEFAULT '{}'
        CHECK (weekly_off <@ '{1,2,3,4,5,6,7}' AND cardinality(weekly_off) < 7)
);
INSERT INTO core.work_calendar DEFAULT VALUES;
CREATE TABLE core.days_off (
    day date PRIMARY KEY,
    title text NOT NULL CHECK (btrim(title) <> '' AND length(title) <= 100)
);
ALTER TABLE core.work_calendar ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.days_off ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_all ON core.work_calendar TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_all ON core.days_off TO core_service USING (true) WITH CHECK (true);
GRANT SELECT, UPDATE ON core.work_calendar TO core_service;
GRANT SELECT, INSERT, DELETE ON core.days_off TO core_service;
CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.work_calendar
    FOR EACH ROW EXECUTE FUNCTION core.audit();
CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.days_off
    FOR EACH ROW EXECUTE FUNCTION core.audit();

CREATE FUNCTION core.is_workday(day date) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN NOT EXISTS (SELECT FROM core.days_off WHERE days_off.day = is_workday.day)
    AND NOT EXISTS (
        SELECT FROM core.work_calendar
        WHERE extract(isodow FROM is_workday.day)::smallint = ANY (work_calendar.weekly_off)
    );

CREATE FUNCTION core.due_after(start timestamptz, number integer, unit text) RETURNS timestamptz
LANGUAGE plpgsql STABLE
SET search_path = ''
AS $$
DECLARE
    zone text := core.system_timezone();
    local timestamp := start AT TIME ZONE zone;
    day date := local::date;
    remaining integer := number;
BEGIN
    IF unit = 'hours' THEN
        RETURN start + make_interval(hours => number);
    ELSIF unit = 'days' THEN
        RETURN (local + make_interval(days => number)) AT TIME ZONE zone;
    END IF;
    WHILE remaining > 0 AND day < local::date + 20000 LOOP
        day := day + 1;
        IF core.is_workday(day) THEN
            remaining := remaining - 1;
        END IF;
    END LOOP;
    RETURN (day + local::time) AT TIME ZONE zone;
END
$$;

CREATE FUNCTION core.end_of_day(day date) RETURNS timestamptz
LANGUAGE sql STABLE
SET search_path = ''
RETURN ((day + 1)::timestamp AT TIME ZONE core.system_timezone()) - interval '1 second';
GRANT EXECUTE ON FUNCTION core.is_workday(date), core.due_after(timestamptz, integer, text),
    core.end_of_day(date) TO authenticated;

-- Mỗi dòng là một lần bấm. to_state trống khi còn chờ người khác cùng bấm
CREATE TABLE core.row_steps (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    row_id bigint NOT NULL,
    state_at timestamptz NOT NULL,
    action text,
    title text NOT NULL,
    from_state text NOT NULL,
    from_title text NOT NULL,
    to_state text,
    to_title text,
    actor text,
    on_behalf text,
    note text,
    at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX row_steps_row ON core.row_steps (app, table_name, row_id, id);
CREATE INDEX row_steps_actor ON core.row_steps (app, table_name, actor);
ALTER TABLE core.row_steps ENABLE ROW LEVEL SECURITY;
CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.row_steps
    FOR EACH ROW EXECUTE FUNCTION core.audit();

-- Ủy quyền theo khoảng ngày, hoặc chuyển một dòng ở một bước cho người khác xử lý
CREATE TABLE core.delegations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    giver text NOT NULL,
    receiver text NOT NULL,
    from_day date,
    to_day date,
    table_name text,
    row_id bigint,
    state_at timestamptz,
    note text CHECK (length(note) <= 500),
    created_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz,
    CHECK (giver <> receiver),
    CHECK (from_day <= to_day),
    CHECK ((row_id IS NULL) = (from_day IS NOT NULL AND to_day IS NOT NULL)),
    CHECK ((row_id IS NULL) = (table_name IS NULL) AND (row_id IS NULL) = (state_at IS NULL))
);
CREATE INDEX delegations_receiver ON core.delegations (app, receiver) WHERE ended_at IS NULL;
CREATE INDEX delegations_giver ON core.delegations (app, giver) WHERE ended_at IS NULL;
CREATE INDEX delegations_row ON core.delegations (app, table_name, row_id) WHERE row_id IS NOT NULL;
ALTER TABLE core.delegations ENABLE ROW LEVEL SECURITY;
CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.delegations
    FOR EACH ROW EXECUTE FUNCTION core.audit();

-- Người thao tác, hoặc NULL khi hệ thống tự thực hiện trong lời gọi của người dùng
CREATE FUNCTION core.actor() RETURNS text
LANGUAGE sql STABLE
SET search_path = ''
RETURN CASE WHEN coalesce(pg_catalog.current_setting('saigonos.system', true), '') = 'on' THEN NULL ELSE core.uid() END;

CREATE FUNCTION core.today() RETURNS date
LANGUAGE sql STABLE
SET search_path = ''
RETURN (now() AT TIME ZONE core.system_timezone())::date;

-- Người đang thao tác, và những người đã ủy quyền hoặc chuyển việc cho người này
CREATE FUNCTION core.hats(name text)
RETURNS TABLE (id text, unit text, roles text[], row_id bigint, state_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    WITH caller AS (SELECT core.uid() AS id, core.calling_app() AS app)
    SELECT caller.id, core.unit(),
        ARRAY(SELECT pg_catalog.jsonb_array_elements_text(core.claims() #> '{realm_access,roles}')),
        NULL::bigint, NULL::timestamptz
    FROM caller WHERE caller.id IS NOT NULL
    UNION ALL
    SELECT people.id, people.unit,
        ARRAY(SELECT held.role FROM core.people_roles AS held WHERE held.person = people.id),
        given.row_id, given.state_at
    FROM caller
    JOIN core.delegations AS given ON given.app = caller.app AND given.receiver = caller.id
    JOIN core.people ON people.id = given.giver AND people.active
    WHERE given.ended_at IS NULL AND CASE
        WHEN given.row_id IS NULL THEN core.today() BETWEEN given.from_day AND given.to_day
        ELSE given.table_name = hats.name
    END
$$;

-- Mọi người đang có role của ứng dụng
CREATE FUNCTION core.crew() RETURNS TABLE (id text, unit text, roles text[])
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT people.id, people.unit, pg_catalog.array_agg(held.role)
    FROM core.people JOIN core.people_roles AS held ON held.person = people.id
    WHERE people.active AND held.role = ANY (core.app_roles(core.calling_app()))
    GROUP BY people.id
$$;

CREATE FUNCTION core.handed_to(name text, item bigint, since timestamptz, person text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN (
    SELECT given.receiver FROM core.delegations AS given
    WHERE given.app = core.calling_app() AND given.table_name = name AND given.row_id = item
        AND given.state_at = since AND given.giver = person AND given.ended_at IS NULL
    ORDER BY given.id DESC LIMIT 1
);

-- action trống là đã bỏ phiếu cho bất kỳ hành động nào ở lần tới trạng thái này
CREATE FUNCTION core.voted(name text, item bigint, since timestamptz, action text, person text)
RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN EXISTS (
    SELECT FROM core.row_steps AS steps
    WHERE steps.app = core.calling_app() AND steps.table_name = name AND steps.row_id = item
        AND steps.state_at = since AND steps.action = coalesce(voted.action, steps.action)
        AND coalesce(steps.on_behalf, steps.actor) = person
);

CREATE FUNCTION core.voters(name text, item bigint, since timestamptz, action text) RETURNS text[]
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN ARRAY(
    SELECT coalesce(steps.on_behalf, steps.actor) FROM core.row_steps AS steps
    WHERE steps.app = core.calling_app() AND steps.table_name = name AND steps.row_id = item
        AND steps.state_at = since AND steps.action = voters.action
    ORDER BY steps.id
);

-- Các dòng mà người đang thao tác đã từng xử lý
CREATE FUNCTION core.acted(name text) RETURNS SETOF bigint
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT DISTINCT steps.row_id FROM core.row_steps AS steps
    WHERE steps.app = core.calling_app() AND steps.table_name = acted.name
        AND steps.actor = core.uid()
$$;

CREATE FUNCTION core.names_of(ids text[]) RETURNS TABLE (id text, full_name text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT people.id, people.full_name FROM core.people
    WHERE core.calling_app() IS NOT NULL AND people.id = ANY (ids)
    ORDER BY people.full_name COLLATE "vi-x-icu", people.id
$$;

CREATE FUNCTION core.listed_names(ids text[], most integer DEFAULT 3) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN (
    WITH found AS (
        SELECT known.full_name, pg_catalog.row_number() OVER () AS place, pg_catalog.count(*) OVER () AS total
        FROM core.names_of(ids) AS known
    )
    SELECT pg_catalog.string_agg(full_name, ', ' ORDER BY place)
        || CASE WHEN max(total) > most THEN pg_catalog.format(' và %s người khác', max(total) - most) ELSE '' END
    FROM found WHERE place <= most
);

CREATE FUNCTION core.wait_turn() RETURNS void
LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = ''
AS $$ SELECT pg_catalog.pg_advisory_xact_lock('core.audit_log'::pg_catalog.regclass::oid::bigint) $$;

CREATE FUNCTION core.record_step(
    name text, item bigint, since timestamptz, action text, title text, from_state text,
    from_title text, to_state text, to_title text, on_behalf text, note text
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.calling_app();
BEGIN
    IF target IS NULL THEN
        RAISE EXCEPTION 'Chỉ ứng dụng ghi được quá trình xử lý' USING ERRCODE = 'insufficient_privilege';
    END IF;
    INSERT INTO core.row_steps (
        app, table_name, row_id, state_at, action, title, from_state, from_title, to_state, to_title,
        actor, on_behalf, note
    ) VALUES (
        target, name, item, since, action, title, from_state, from_title, to_state, to_title,
        core.actor(), on_behalf, note
    );
    IF to_state IS NOT NULL THEN
        UPDATE core.delegations AS given SET ended_at = now()
        WHERE given.app = target AND given.table_name = record_step.name AND given.row_id = item
            AND given.ended_at IS NULL;
    END IF;
END
$$;

CREATE FUNCTION core.steps_of(name text, item bigint)
RETURNS TABLE (
    at timestamptz, title text, from_title text, to_state text, to_title text, actor text,
    on_behalf text, note text
)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.calling_app();
BEGIN
    IF NOT core.row_seen(target, name, item) THEN
        RETURN;
    END IF;
    RETURN QUERY
    SELECT steps.at, steps.title, steps.from_title, steps.to_state, steps.to_title, doer.full_name,
        other.full_name, steps.note
    FROM core.row_steps AS steps
    LEFT JOIN core.people AS doer ON doer.id = steps.actor
    LEFT JOIN core.people AS other ON other.id = steps.on_behalf
    WHERE steps.app = target AND steps.table_name = steps_of.name AND steps.row_id = item
    ORDER BY steps.id;
END
$$;

CREATE FUNCTION core.forget_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := (SELECT apps.name FROM core.apps WHERE apps.schema_name = TG_TABLE_SCHEMA);
BEGIN
    DELETE FROM core.row_steps AS steps
    WHERE steps.app = target AND steps.table_name = TG_TABLE_NAME AND steps.row_id = OLD.id;
    DELETE FROM core.delegations AS given
    WHERE given.app = target AND given.table_name = TG_TABLE_NAME AND given.row_id = OLD.id;
    RETURN NULL;
END
$$;

CREATE FUNCTION core.deputies(people text[]) RETURNS text[]
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN ARRAY(
    SELECT given.receiver FROM core.delegations AS given
    WHERE given.app = core.calling_app() AND given.giver = ANY (people) AND given.row_id IS NULL
        AND given.ended_at IS NULL AND core.today() BETWEEN given.from_day AND given.to_day
);

CREATE FUNCTION core.plain_line(value text, longest integer) RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = ''
RETURN left(btrim(regexp_replace(value, '[[:cntrl:]]+', ' ', 'g')), longest);

CREATE FUNCTION core.tell(people text[], key text, title text, body text, link text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    person text;
BEGIN
    FOR person IN
        SELECT known.id FROM core.people AS known
        WHERE known.active AND known.id = ANY (people) AND known.id IS DISTINCT FROM core.actor()
        ORDER BY known.id
    LOOP
        PERFORM core.notify(
            recipient => person, dedup_key => key, title => core.plain_line(title, 200),
            body => left(body, 2000), link => link, telegram_personal => true
        );
    END LOOP;
END
$$;

CREATE FUNCTION core.row_link(name text, item bigint) RETURNS text
LANGUAGE sql STABLE
SET search_path = ''
RETURN pg_catalog.format('/apps/%s/du-lieu/%s/%s', core.calling_app(), name, item);

CREATE FUNCTION core.moment_text(at timestamptz) RETURNS text
LANGUAGE sql STABLE
SET search_path = ''
RETURN to_char(at AT TIME ZONE core.system_timezone(), 'HH24:MI "ngày" DD/MM/YYYY');

CREATE FUNCTION core.tell_state(
    name text, item bigint, kind text, label text, owner text, owner_name text, state_title text,
    state_at timestamptz, due_at timestamptz, waiting text[], note text
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    key text := pg_catalog.format('%s.%s.%s', name, item, extract(epoch FROM state_at));
    everyone text[] := waiting || array_remove(core.deputies(waiting), owner);
    doer text := (SELECT people.full_name FROM core.people WHERE people.id = core.actor());
    said text := coalesce(E'\nÝ kiến: ' || note, '');
BEGIN
    PERFORM core.tell(
        everyone, key || '.wait', label || ' đang chờ bạn xử lý',
        pg_catalog.format('%s%s đang ở trạng thái %s.', kind, ' của ' || owner_name, state_title)
            || coalesce(' Hạn xử lý là ' || core.moment_text(due_at) || '.', '') || said,
        core.row_link(name, item)
    );
    IF owner <> ALL (everyone) THEN
        PERFORM core.tell(
            ARRAY[owner], key || '.owner', pg_catalog.format('%s đã chuyển sang %s', label, state_title),
            coalesce('Người thực hiện: ' || doer || '.', 'Hệ thống tự thực hiện.') || said,
            core.row_link(name, item)
        );
    END IF;
END
$$;

CREATE FUNCTION core.tell_handed(
    name text, item bigint, kind text, label text, owner_name text, state_title text,
    state_at timestamptz, receiver text, note text
) RETURNS void
LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT core.tell(
        ARRAY[receiver],
        pg_catalog.format('%s.%s.%s.%s', name, item, extract(epoch FROM state_at), receiver),
        label || ' được chuyển cho bạn xử lý',
        pg_catalog.format('%s%s đang ở trạng thái %s.', kind, ' của ' || owner_name, state_title)
            || coalesce(E'\nÝ kiến: ' || note, ''),
        core.row_link(name, item)
    )
$$;

-- Trả về NULL khi có người không giữ role cần có
CREATE FUNCTION core.people_names(people text[], of_role text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN (
    SELECT CASE WHEN pg_catalog.count(found.name) = pg_catalog.count(*)
        THEN pg_catalog.string_agg(found.name, ', ' ORDER BY list.place) END
    FROM pg_catalog.unnest(people) WITH ORDINALITY AS list (id, place)
    CROSS JOIN LATERAL (SELECT core.person_name(list.id, of_role) AS name) AS found
);

CREATE FUNCTION core.hand_over(
    name text, item bigint, since timestamptz, giver text, receiver text, note text
) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    found text := (
        SELECT known.full_name FROM core.crew() AS member JOIN core.people AS known ON known.id = member.id
        WHERE member.id = receiver
    );
BEGIN
    IF found IS NULL THEN
        RAISE EXCEPTION 'Người này chưa có vai trò nào trong ứng dụng.' USING ERRCODE = 'PT422';
    END IF;
    UPDATE core.delegations AS given SET ended_at = now()
    WHERE given.app = core.calling_app() AND given.table_name = hand_over.name AND given.row_id = item
        AND given.state_at = since AND given.giver = hand_over.giver AND given.ended_at IS NULL;
    INSERT INTO core.delegations (app, giver, receiver, table_name, row_id, state_at, note)
    VALUES (core.calling_app(), giver, receiver, name, item, since, note);
    RETURN found;
END
$$;

GRANT EXECUTE ON FUNCTION core.hats(text), core.crew(), core.handed_to(text, bigint, timestamptz, text),
    core.voted(text, bigint, timestamptz, text, text), core.voters(text, bigint, timestamptz, text),
    core.acted(text), core.names_of(text[]), core.listed_names(text[], integer), core.wait_turn(),
    core.record_step(text, bigint, timestamptz, text, text, text, text, text, text, text, text),
    core.steps_of(text, bigint), core.forget_row(), core.deputies(text[]),
    core.tell(text[], text, text, text, text), core.row_link(text, bigint), core.moment_text(timestamptz),
    core.plain_line(text, integer),
    core.tell_state(text, bigint, text, text, text, text, text, timestamptz, timestamptz, text[], text),
    core.tell_handed(text, bigint, text, text, text, text, timestamptz, text, text),
    core.people_names(text[], text), core.hand_over(text, bigint, timestamptz, text, text, text),
    core.actor(), core.today() TO authenticated;
