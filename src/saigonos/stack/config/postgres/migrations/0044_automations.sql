-- SPDX-License-Identifier: Apache-2.0
ALTER TABLE core.people ADD COLUMN email text;

CREATE TABLE core.automation_switches (
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    automation text NOT NULL,
    turned_off_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (app, table_name, automation)
);
CREATE TABLE core.automation_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    automation text NOT NULL,
    title text NOT NULL,
    row_id bigint,
    key text NOT NULL,
    depth integer NOT NULL DEFAULT 0,
    status text NOT NULL CHECK (status IN ('waiting', 'done', 'failed', 'stopped')),
    code text,
    error text,
    attempts integer NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    CONSTRAINT automation_runs_once UNIQUE NULLS NOT DISTINCT (app, table_name, automation, row_id, key)
);
CREATE INDEX automation_runs_waiting ON core.automation_runs (id) WHERE status = 'waiting';
CREATE INDEX automation_runs_shown ON core.automation_runs (app, id DESC);
-- Các dòng do một việc tự động vừa đổi trong cùng transaction, để biết chuỗi đã dài bao nhiêu
CREATE TABLE core.automation_touches (
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    row_id bigint NOT NULL,
    transaction xid8 NOT NULL,
    depth integer NOT NULL,
    made_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (app, table_name, row_id, transaction)
);
ALTER TABLE core.automation_switches ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.automation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.automation_touches ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_all ON core.automation_switches TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_all ON core.automation_runs TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_all ON core.automation_touches TO core_service USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, DELETE ON core.automation_switches TO core_service;
GRANT SELECT, INSERT, UPDATE, DELETE ON core.automation_runs TO core_service;
GRANT SELECT, DELETE ON core.automation_touches TO core_service;
CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.automation_switches
    FOR EACH ROW EXECUTE FUNCTION core.audit();

-- Nhập nhiều dòng một lúc thì chỉ báo cho người xử lý ở 20 dòng đầu
CREATE FUNCTION core.few_started() RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    started integer := coalesce(nullif(current_setting('saigonos.started', true), ''), '0')::integer + 1;
BEGIN
    PERFORM set_config('saigonos.started', started::text, true);
    RETURN started <= 20;
END
$$;

-- Số theo cách viết tiếng Việt: 1.234.567,5
CREATE FUNCTION core.number_text(value numeric) RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = ''
RETURN (
    SELECT CASE WHEN value < 0 THEN '-' ELSE '' END
        || translate(to_char(trunc(abs(value)), 'FM999,999,999,999,999,999,999,990'), ',', '.')
        || CASE WHEN digits <> '' THEN ',' || digits ELSE '' END
    FROM (SELECT split_part(trim_scale(abs(value))::text, '.', 2) AS digits) AS parts
);

CREATE FUNCTION core.touch(name text, item bigint, run bigint) RETURNS void
LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = ''
AS $$
    INSERT INTO core.automation_touches AS touches (app, table_name, row_id, transaction, depth)
    SELECT runs.app, name, item, pg_catalog.pg_current_xact_id(), runs.depth + 1
    FROM core.automation_runs AS runs WHERE runs.id = run AND runs.app = core.calling_app()
    ON CONFLICT ON CONSTRAINT automation_touches_pkey
        DO UPDATE SET depth = greatest(touches.depth, excluded.depth)
$$;

-- Lỗi của việc tự động được ghi vào nhật ký, không làm hỏng thao tác của người dùng
CREATE FUNCTION core.perform_run(run bigint) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    job core.automation_runs;
    before text := current_setting('saigonos.chain', true);
    problem text;
    sort text;
BEGIN
    SELECT * INTO job FROM core.automation_runs AS runs
    WHERE runs.id = run AND runs.app = core.calling_app() FOR UPDATE;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    BEGIN
        PERFORM set_config('saigonos.chain', (job.depth + 1)::text, true);
        EXECUTE format(
            'SELECT %I.%I($1, $2)', replace(job.app, '-', '_'),
            format('run_%s_%s', job.table_name, job.automation)
        ) USING job.row_id, run;
    EXCEPTION WHEN OTHERS THEN
        problem := left(SQLERRM, 1000);
        sort := SQLSTATE;
    END;
    PERFORM set_config('saigonos.chain', coalesce(before, ''), true);
    UPDATE core.automation_runs AS runs
    SET status = CASE WHEN problem IS NULL THEN 'done' ELSE 'failed' END, error = problem,
        code = sort, attempts = runs.attempts + 1, finished_at = clock_timestamp()
    WHERE runs.id = run;
    RETURN problem;
END
$$;

CREATE FUNCTION core.automate(name text, automation text, title text, item bigint, key text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.calling_app();
    depth integer := greatest(
        nullif(current_setting('saigonos.chain', true), '')::integer,
        (
            SELECT touches.depth FROM core.automation_touches AS touches
            WHERE touches.app = target AND touches.table_name = name AND touches.row_id = item
                AND touches.transaction = pg_current_xact_id()
        ),
        0
    );
    run bigint;
BEGIN
    IF EXISTS (
        SELECT FROM core.automation_switches AS switches
        WHERE switches.app = target AND switches.table_name = name
            AND switches.automation = automate.automation
    ) THEN
        RETURN;
    END IF;
    INSERT INTO core.automation_runs (app, table_name, automation, title, row_id, key, depth, status, error)
    VALUES (
        target, name, automation, title, item, key, depth,
        CASE WHEN depth >= 5 THEN 'stopped' ELSE 'waiting' END,
        CASE WHEN depth >= 5 THEN 'Đã dừng vì các việc tự động gọi nhau quá 5 lượt.' END
    )
    ON CONFLICT ON CONSTRAINT automation_runs_once DO NOTHING
    RETURNING id INTO run;
    IF run IS NOT NULL AND depth < 5 THEN
        PERFORM core.perform_run(run);
    END IF;
END
$$;

-- Xếp hàng các dòng tới lượt chạy theo giờ. Với lịch, once_key đánh dấu lịch của ngày này đã xếp hàng
CREATE FUNCTION core.queue_timed(
    app text, name text, automation text, title text, key text, day date, scheduled boolean, rowless boolean
) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    made integer;
BEGIN
    IF EXISTS (
        SELECT FROM core.automation_switches AS switches
        WHERE switches.app = queue_timed.app AND switches.table_name = name
            AND switches.automation = queue_timed.automation
    ) THEN
        RETURN 0;
    END IF;
    IF scheduled THEN
        INSERT INTO core.automation_runs (app, table_name, automation, title, key, status, finished_at)
        VALUES (
            app, name, automation, title, key,
            CASE WHEN rowless THEN 'waiting' ELSE 'done' END, CASE WHEN NOT rowless THEN now() END
        )
        ON CONFLICT ON CONSTRAINT automation_runs_once DO NOTHING;
        IF NOT FOUND OR rowless THEN
            RETURN CASE WHEN FOUND THEN 1 ELSE 0 END;
        END IF;
    END IF;
    EXECUTE format(
        'INSERT INTO core.automation_runs (app, table_name, automation, title, row_id, key, status) '
        'SELECT $1, $2, $3, $4, found, $5, ''waiting'' FROM %I.%I($6) AS found LIMIT 10000 '
        'ON CONFLICT ON CONSTRAINT automation_runs_once DO NOTHING',
        replace(app, '-', '_'), format('rows_%s_%s', name, automation)
    ) USING app, name, automation, title, key, day;
    GET DIAGNOSTICS made = ROW_COUNT;
    RETURN made;
END
$$;

CREATE FUNCTION core.tell_people(
    people text[], emails text[], key text, title text, body text, link text, by_email boolean, to_group boolean
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    person record;
    address text;
    shown text := coalesce(nullif(core.plain_line(title, 200), ''), 'Thông báo');
    said text := nullif(left(btrim(body), 2000), '');
BEGIN
    FOR person IN
        SELECT known.id, known.email FROM core.people AS known
        WHERE known.active AND known.id = ANY (people) ORDER BY known.id
    LOOP
        PERFORM core.notify(
            recipient => person.id, dedup_key => key, title => shown, body => said, link => link,
            telegram_personal => true
        );
        IF by_email AND person.email IS NOT NULL THEN
            emails := emails || person.email;
        END IF;
    END LOOP;
    FOR address IN SELECT DISTINCT lower(given) FROM unnest(emails) AS given WHERE given IS NOT NULL LOOP
        PERFORM core.send_email(address => address, dedup_key => key, title => shown, body => said, link => link);
    END LOOP;
    IF to_group THEN
        INSERT INTO core.deliveries (app, channel, dedup_key, title, body, link)
        VALUES (core.calling_app(), 'telegram', key, shown, said, link)
        ON CONFLICT ON CONSTRAINT deliveries_dedup DO NOTHING;
    END IF;
END
$$;

GRANT EXECUTE ON FUNCTION core.few_started(), core.number_text(numeric), core.touch(text, bigint, bigint), core.automate(text, text, text, bigint, text),
    core.tell_people(text[], text[], text, text, text, text, boolean, boolean) TO authenticated;
GRANT EXECUTE ON FUNCTION core.perform_run(bigint) TO workflow;
GRANT EXECUTE ON FUNCTION core.queue_timed(text, text, text, text, text, date, boolean, boolean),
    core.today() TO core_service;
