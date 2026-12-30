-- SPDX-License-Identifier: Apache-2.0
-- Các dòng vừa đổi trạng thái hoặc hạn. Service core đọc bảng này rồi đưa quy trình trên Operaton tới đúng bước
CREATE TABLE core.row_moves (
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    row_id bigint NOT NULL,
    version bigint NOT NULL DEFAULT 1,
    failures integer NOT NULL DEFAULT 0,
    next_at timestamptz NOT NULL DEFAULT now(),
    error text,
    PRIMARY KEY (app, table_name, row_id)
);
CREATE INDEX row_moves_next ON core.row_moves (next_at);
CREATE TABLE core.row_flows (
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    row_id bigint NOT NULL,
    instance_id text NOT NULL,
    definition_id text NOT NULL,
    state text NOT NULL,
    state_at timestamptz NOT NULL,
    due_at timestamptz,
    PRIMARY KEY (app, table_name, row_id)
);
ALTER TABLE core.row_moves ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.row_flows ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_all ON core.row_moves TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_all ON core.row_flows TO core_service USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON core.row_moves, core.row_flows TO core_service;

CREATE FUNCTION core.flow_changed() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF ROW(NEW.state_at, NEW.due_at) IS NOT DISTINCT FROM ROW(OLD.state_at, OLD.due_at) THEN
            RETURN NULL;
        END IF;
    END IF;
    INSERT INTO core.row_moves AS moves (app, table_name, row_id)
    SELECT apps.name, TG_TABLE_NAME, coalesce(NEW.id, OLD.id) FROM core.apps
    WHERE apps.schema_name = TG_TABLE_SCHEMA
    ON CONFLICT ON CONSTRAINT row_moves_pkey
        DO UPDATE SET version = moves.version + 1, failures = 0, next_at = now();
    PERFORM pg_notify('row_moves', '');
    RETURN NULL;
END
$$;
GRANT EXECUTE ON FUNCTION core.flow_changed() TO authenticated;

CREATE FUNCTION core.flow_row(app text, name text, item bigint)
RETURNS TABLE (state text, state_at timestamptz, due_at timestamptz)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    IF to_regclass(format('%I.%I', replace(app, '-', '_'), name)) IS NOT NULL THEN
        RETURN QUERY EXECUTE format(
            'SELECT state, state_at, due_at FROM %I.%I WHERE id = $1', replace(app, '-', '_'), name
        ) USING item;
    END IF;
END
$$;

-- Các dòng mà quy trình trên Operaton chưa khớp với trạng thái, hoặc dòng không còn nữa
CREATE FUNCTION core.flow_drift(app text, name text, ended text[]) RETURNS SETOF bigint
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    RETURN QUERY EXECUTE format(
        'SELECT coalesce(item.id, flow.row_id) '
        'FROM (SELECT id, state, state_at, due_at FROM %I.%I WHERE state <> ALL ($3)) AS item '
        'FULL JOIN (SELECT * FROM core.row_flows WHERE row_flows.app = $1 AND row_flows.table_name = $2) AS flow '
        'ON flow.row_id = item.id '
        'WHERE ROW(item.state, item.state_at, item.due_at) IS DISTINCT FROM ROW(flow.state, flow.state_at, flow.due_at)',
        replace(app, '-', '_'), name
    ) USING app, name, ended;
END
$$;
GRANT EXECUTE ON FUNCTION core.flow_row(text, text, bigint), core.flow_drift(text, text, text[])
    TO core_service;
GRANT SELECT (name, manifest, removed_at) ON core.apps TO core_service;

CREATE FUNCTION core.step_key(at timestamptz) RETURNS text
LANGUAGE sql IMMUTABLE
SET search_path = ''
RETURN to_char(at AT TIME ZONE 'UTC', 'YYYYMMDDHH24MISSUS');

CREATE FUNCTION core.tell_due(
    name text, item bigint, kind text, label text, owner text, owner_name text, state_title text,
    state_at timestamptz, due_at timestamptz, waiting text[]
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    late boolean := due_at <= now() + interval '1 minute';
    people text[] := waiting || array_remove(core.deputies(waiting), owner);
BEGIN
    PERFORM core.tell(
        CASE WHEN late THEN people || owner ELSE people END,
        format('%s.%s.%s.%s', name, item, extract(epoch FROM state_at), CASE WHEN late THEN 'late' ELSE 'remind' END),
        label || CASE WHEN late THEN ' đã quá hạn xử lý' ELSE ' sắp tới hạn xử lý' END,
        format('%s%s đang ở trạng thái %s. ', kind, ' của ' || owner_name, state_title)
            || 'Hạn xử lý là ' || core.moment_text(due_at) || '.',
        core.row_link(name, item)
    );
END
$$;
GRANT EXECUTE ON FUNCTION core.step_key(timestamptz), core.tell_due(
    text, bigint, text, text, text, text, text, timestamptz, timestamptz, text[]
) TO authenticated;
