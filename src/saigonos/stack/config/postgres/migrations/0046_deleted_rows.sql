-- SPDX-License-Identifier: Apache-2.0
-- Dòng do người dùng xóa được giữ 30 ngày cùng dòng con, file, bước xử lý và trao đổi, để khôi phục được
CREATE TABLE core.deleted_rows (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    row_id bigint NOT NULL,
    whole bigint REFERENCES core.deleted_rows (id) ON DELETE CASCADE,
    content jsonb NOT NULL,
    deleted_by text,
    deleted_by_name text,
    deleted_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT deleted_rows_row UNIQUE (app, table_name, row_id)
);
CREATE INDEX deleted_rows_at ON core.deleted_rows (deleted_at);
CREATE INDEX deleted_rows_whole ON core.deleted_rows (whole);
ALTER TABLE core.deleted_rows ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION core.is_kept(target text, name text, item bigint) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN EXISTS (
    SELECT FROM core.deleted_rows AS kept
    WHERE kept.app = target AND kept.table_name = name AND kept.row_id = item
);

-- Tham số của trigger là tên các bảng con. Việc của hệ thống như chuyển dòng cũ xuống hồ dữ liệu không giữ lại
CREATE FUNCTION core.keep_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := (SELECT apps.name FROM core.apps WHERE apps.schema_name = TG_TABLE_SCHEMA);
    kept bigint;
    part text;
BEGIN
    IF core.uid() IS NULL OR target IS NULL THEN
        RETURN OLD;
    END IF;
    INSERT INTO core.deleted_rows (app, table_name, row_id, content, deleted_by, deleted_by_name)
    VALUES (target, TG_TABLE_NAME, OLD.id, to_jsonb(OLD) - 'search_text', core.uid(), core.full_name())
    RETURNING id INTO kept;
    FOREACH part IN ARRAY coalesce(TG_ARGV, '{}') LOOP
        EXECUTE format(
            'INSERT INTO core.deleted_rows (app, table_name, row_id, whole, content, deleted_by, deleted_by_name) '
            'SELECT $1, %2$L, line.id, $2, to_jsonb(line) - ''search_text'', core.uid(), core.full_name() '
            'FROM %1$I.%2$I AS line WHERE line.parent = $3 ORDER BY line.position, line.id',
            TG_TABLE_SCHEMA, part
        ) USING target, kept, OLD.id;
    END LOOP;
    RETURN OLD;
END
$$;

CREATE FUNCTION core.forget(target text, name text, item bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    DELETE FROM core.row_steps AS steps
    WHERE steps.app = target AND steps.table_name = name AND steps.row_id = item;
    DELETE FROM core.delegations AS given
    WHERE given.app = target AND given.table_name = name AND given.row_id = item;
    DELETE FROM core.row_comments AS said
    WHERE said.app = target AND said.table_name = name AND said.row_id = item;
    DELETE FROM core.file_links AS links
    WHERE links.app = target AND links.table_name = name AND links.row_id = item;
END
$$;

CREATE OR REPLACE FUNCTION core.forget_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := (SELECT apps.name FROM core.apps WHERE apps.schema_name = TG_TABLE_SCHEMA);
BEGIN
    IF NOT core.is_kept(target, TG_TABLE_NAME, OLD.id) THEN
        PERFORM core.forget(target, TG_TABLE_NAME, OLD.id);
    END IF;
    RETURN NULL;
END
$$;

CREATE OR REPLACE FUNCTION core.link_files(name text, item bigint, field text, given jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.calling_app();
BEGIN
    IF target IS NULL OR (given IS NULL AND core.is_kept(target, name, item)) THEN
        RETURN;
    END IF;
    DELETE FROM core.file_links AS links
    WHERE links.app = target AND links.table_name = link_files.name AND links.row_id = item
        AND links.field = link_files.field
        AND NOT coalesce(given, '[]') @> jsonb_build_array(jsonb_build_object('id', links.file_id));
    INSERT INTO core.file_links (file_id, app, table_name, row_id, field)
    SELECT (value ->> 'id')::uuid, target, link_files.name, item, link_files.field
    FROM jsonb_array_elements(coalesce(given, '[]'))
    ON CONFLICT DO NOTHING;
END
$$;

CREATE FUNCTION core.kept_for() RETURNS interval
LANGUAGE sql IMMUTABLE
SET search_path = ''
RETURN interval '30 days';

CREATE FUNCTION core.deleted_of(name text)
RETURNS TABLE (row_id bigint, content jsonb, deleted_at timestamptz, deleted_by_name text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT kept.row_id, kept.content, kept.deleted_at, kept.deleted_by_name
    FROM core.deleted_rows AS kept
    WHERE kept.app = core.calling_app() AND kept.table_name = name AND kept.whole IS NULL
        AND kept.deleted_at > now() - core.kept_for()
$$;

CREATE FUNCTION core.kept_rows(name text, item bigint)
RETURNS TABLE (table_name text, row_id bigint, content jsonb)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT kept.table_name, kept.row_id, kept.content
    FROM core.deleted_rows AS main
    JOIN core.deleted_rows AS kept ON main.id IN (kept.id, kept.whole)
    WHERE main.app = core.calling_app() AND main.table_name = name AND main.row_id = item AND main.whole IS NULL
    ORDER BY kept.whole NULLS FIRST, kept.id
$$;

-- Lựa chọn hoặc trạng thái đã được thay sau lúc xóa thì lấy giá trị thay thế
CREATE FUNCTION core.replaced(content jsonb, moved jsonb) RETURNS jsonb
LANGUAGE sql IMMUTABLE
SET search_path = ''
RETURN content || coalesce((
    SELECT jsonb_object_agg(cell.key, CASE jsonb_typeof(cell.value)
        WHEN 'array' THEN (
            SELECT jsonb_agg(DISTINCT coalesce(moved -> cell.key -> (one #>> '{}'), one))
            FROM jsonb_array_elements(cell.value) AS one
        )
        ELSE coalesce(moved -> cell.key -> (cell.value #>> '{}'), cell.value)
    END)
    FROM jsonb_each(content) AS cell WHERE moved ? cell.key
), '{}');

-- Trường đã chuyển sang chọn nhiều sau lúc xóa thì giá trị cũ thành danh sách có một phần tử
CREATE FUNCTION core.fitted(content jsonb, target regclass) RETURNS jsonb
LANGUAGE sql STABLE
SET search_path = ''
RETURN content || coalesce((
    SELECT jsonb_object_agg(attribute.attname, jsonb_build_array(content -> attribute.attname::text))
    FROM pg_catalog.pg_attribute AS attribute
    JOIN pg_catalog.pg_type AS kind ON kind.oid = attribute.atttypid
    WHERE attribute.attrelid = target AND attribute.attnum > 0 AND kind.typcategory = 'A'
        AND jsonb_typeof(content -> attribute.attname::text) NOT IN ('array', 'null')
), '{}');

-- Chạy bằng role của ứng dụng, gọi từ hàm restore_<bảng>. Công thức được thêm sau lúc xóa thì được tính
CREATE FUNCTION core.put_back(name text, item bigint, moved jsonb, computed jsonb) RETURNS void
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    kept record;
    target regclass;
    names text;
    missing text;
BEGIN
    FOR kept IN SELECT * FROM core.kept_rows(name, item) LOOP
        target := format('%I.%I', replace(core.calling_app(), '-', '_'), kept.table_name)::regclass;
        SELECT string_agg(format('%s.%s', kept.table_name, field), ',') INTO missing
        FROM jsonb_array_elements_text(computed -> kept.table_name) AS field WHERE NOT kept.content ? field;
        EXECUTE format('SET LOCAL saigonos.recalculating = %L', coalesce(format(',%s,', missing), ''));
        SELECT string_agg(format('%I', attribute.attname), ', ' ORDER BY attribute.attnum) INTO names
        FROM pg_catalog.pg_attribute AS attribute
        WHERE attribute.attrelid = target AND attribute.attnum > 0 AND NOT attribute.attisdropped
            AND attribute.attgenerated = '' AND kept.content ? attribute.attname;
        EXECUTE format(
            'INSERT INTO %1$s (%2$s) OVERRIDING SYSTEM VALUE '
            'SELECT %2$s FROM pg_catalog.jsonb_populate_record(NULL::%1$s, $1)',
            target, names
        ) USING core.replaced(core.fitted(kept.content, target), moved -> kept.table_name);
    END LOOP;
    SET LOCAL saigonos.recalculating = '';
EXCEPTION WHEN integrity_constraint_violation THEN
    -- Chi tiết lỗi của PostgreSQL ghi cả dòng, gồm các trường mà người khôi phục không được xem
    RAISE EXCEPTION USING ERRCODE = SQLSTATE, MESSAGE = SQLERRM;
END
$$;

CREATE FUNCTION core.drop_kept(name text, item bigint) RETURNS void
LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = ''
AS $$
    DELETE FROM core.deleted_rows AS kept
    WHERE kept.app = core.calling_app() AND kept.table_name = name AND kept.row_id = item AND kept.whole IS NULL
$$;
GRANT EXECUTE ON FUNCTION core.keep_row(), core.deleted_of(text), core.kept_rows(text, bigint),
    core.put_back(text, bigint, jsonb, jsonb), core.fitted(jsonb, regclass), core.replaced(jsonb, jsonb),
    core.drop_kept(text, bigint) TO authenticated;

CREATE FUNCTION core.drop_deleted_rows() RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    old record;
    gone integer := 0;
BEGIN
    FOR old IN
        DELETE FROM core.deleted_rows AS kept WHERE kept.deleted_at <= now() - core.kept_for()
        RETURNING kept.app, kept.table_name, kept.row_id
    LOOP
        PERFORM core.forget(old.app, old.table_name, old.row_id);
        gone := gone + 1;
    END LOOP;
    RETURN gone;
END
$$;
GRANT EXECUTE ON FUNCTION core.drop_deleted_rows() TO core_service;

-- Ứng dụng xóa hẳn rồi cài đặt lại dùng lại các số id cũ, nên lấy từ lần thêm dòng gần nhất. Dòng được khôi phục
-- có cùng lúc tạo với dòng đã xóa ngay trước đó
CREATE OR REPLACE FUNCTION core.row_history(name text, item bigint, fields text[])
RETURNS TABLE (at timestamptz, actor text, operation text, changes jsonb)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    app text := core.calling_app();
    target text := (SELECT apps.schema_name FROM core.apps WHERE apps.name = app);
BEGIN
    IF NOT core.row_seen(app, name, item) THEN
        RETURN;
    END IF;
    RETURN QUERY
    WITH events AS (
        SELECT log.id, log.occurred_at, log.actor AS person, log.old_row, log.new_row,
            CASE WHEN log.operation = 'INSERT'
                AND lag(log.operation) OVER place = 'DELETE'
                AND lag(log.old_row ->> 'created_at') OVER place = log.new_row ->> 'created_at'
                THEN 'RESTORE' ELSE log.operation END AS done
        FROM core.audit_log AS log
        WHERE log.table_schema = target AND log.table_name = row_history.name
            AND coalesce(log.new_row, log.old_row) ->> 'id' = item::text
        WINDOW place AS (ORDER BY log.id)
    )
    SELECT events.occurred_at, people.full_name, events.done, changed.fields
    FROM events
    LEFT JOIN core.people ON people.id = events.person
    CROSS JOIN LATERAL (
        SELECT jsonb_object_agg(field, jsonb_build_array(events.old_row -> field, events.new_row -> field)) AS fields
        FROM unnest(row_history.fields) AS field
        WHERE events.done = 'UPDATE' AND events.old_row -> field IS DISTINCT FROM events.new_row -> field
    ) AS changed
    WHERE events.id >= coalesce((SELECT max(made.id) FROM events AS made WHERE made.done = 'INSERT'), 0)
        AND (events.done <> 'UPDATE' OR changed.fields IS NOT NULL)
    ORDER BY events.id DESC
    LIMIT 200;
END
$$;
