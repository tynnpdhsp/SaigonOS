-- SPDX-License-Identifier: Apache-2.0
CREATE FUNCTION core.system_timezone() RETURNS text
LANGUAGE sql STABLE
SET search_path = ''
-- Múi giờ của máy chủ, không theo header Prefer: timezone của một yêu cầu
RETURN (SELECT reset_val FROM pg_catalog.pg_settings WHERE name = 'TimeZone');
GRANT EXECUTE ON FUNCTION core.system_timezone() TO PUBLIC;

CREATE TABLE core.app_counters (
    schema_name text NOT NULL REFERENCES core.apps (schema_name) ON DELETE CASCADE,
    counter text NOT NULL,
    period text NOT NULL,
    last bigint NOT NULL,
    PRIMARY KEY (schema_name, counter, period)
);
ALTER TABLE core.app_counters ENABLE ROW LEVEL SECURITY;
CREATE POLICY own_counters ON core.app_counters
    USING (schema_name = current_user) WITH CHECK (schema_name = current_user);
GRANT SELECT, INSERT, UPDATE ON core.app_counters TO authenticated;

CREATE FUNCTION core.next_code(counter text, pattern text, at timestamptz) RETURNS text
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    day timestamp := at AT TIME ZONE core.system_timezone();
    digits integer := substring(pattern FROM '\{number:([1-9])\}')::integer;
    number text;
BEGIN
    INSERT INTO core.app_counters AS counters (schema_name, counter, period, last)
    VALUES (
        current_user,
        next_code.counter,
        CASE
            WHEN strpos(pattern, '{month}') > 0 THEN to_char(day, 'YYYY-MM')
            WHEN strpos(pattern, '{year}') > 0 THEN to_char(day, 'YYYY')
            ELSE ''
        END,
        1
    )
    ON CONFLICT ON CONSTRAINT app_counters_pkey DO UPDATE SET last = counters.last + 1
    RETURNING counters.last::text INTO number;
    number := lpad(number, greatest(digits, length(number)), '0');
    RETURN replace(
        replace(regexp_replace(pattern, '\{number:[1-9]\}', number), '{year}', to_char(day, 'YYYY')),
        '{month}', to_char(day, 'MM')
    );
END
$$;
GRANT EXECUTE ON FUNCTION core.next_code(text, text, timestamptz) TO PUBLIC;

-- Lấy khóa của audit log trước khi khóa dòng nào, để hai transaction không chờ nhau
CREATE FUNCTION core.take_turn() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    PERFORM pg_advisory_xact_lock('core.audit_log'::regclass::oid::bigint);
    RETURN NULL;
END
$$;
GRANT EXECUTE ON FUNCTION core.take_turn() TO PUBLIC;

CREATE FUNCTION core.save_row(
    target regclass, parts text[], id bigint, seen timestamptz, data jsonb, lines jsonb
) RETURNS bigint
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    changed text := 'Dữ liệu này vừa được sửa hoặc xóa ở nơi khác. Hãy mở lại trang rồi làm lại.';
    place text := (
        SELECT n.nspname FROM pg_catalog.pg_class AS c
        JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
        WHERE c.oid = target
    );
    names text := (SELECT string_agg(format('%I', key), ', ') FROM jsonb_object_keys(data) AS key);
    saved bigint;
    part text;
    given jsonb;
    kept bigint[];
    found bigint;
    taken text;
BEGIN
    IF names IS NULL THEN
        RAISE EXCEPTION 'Chưa có dữ liệu để lưu' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    IF save_row.id IS NULL THEN
        EXECUTE format(
            'INSERT INTO %1$s (%2$s) SELECT %2$s FROM pg_catalog.jsonb_populate_record(NULL::%1$s, $1) RETURNING id',
            target, names
        ) INTO saved USING data;
    ELSE
        EXECUTE format(
            'UPDATE %1$s AS item SET (%2$s) = (SELECT %2$s FROM pg_catalog.jsonb_populate_record(NULL::%1$s, $1)) '
            'WHERE item.id = $2 AND item.updated_at = $3 RETURNING item.id',
            target, names
        ) INTO saved USING data, save_row.id, seen;
        IF saved IS NULL THEN
            RAISE EXCEPTION '%', changed USING ERRCODE = 'PT409';
        END IF;
    END IF;
    FOREACH part IN ARRAY parts LOOP
        given := lines -> part;
        CONTINUE WHEN jsonb_typeof(given) IS DISTINCT FROM 'array';
        kept := ARRAY(
            SELECT (line ->> 'id')::bigint FROM jsonb_array_elements(given) AS line
            WHERE line ->> 'id' IS NOT NULL
        );
        SELECT coalesce(string_agg(format(', %I', key), '' ORDER BY key), ''),
            coalesce(string_agg(format(', given.%I', key), '' ORDER BY key), '')
        INTO names, taken
        FROM (
            SELECT DISTINCT jsonb_object_keys(line) AS key FROM jsonb_array_elements(given) AS line
        ) AS found
        WHERE key NOT IN ('id', 'parent', 'position');
        EXECUTE format('DELETE FROM %I.%I WHERE parent = $1 AND id <> ALL ($2)', place, part)
            USING saved, kept;
        EXECUTE format(
            'UPDATE %1$I.%2$I AS line SET (position%3$s) = ROW(item.place::integer%4$s) '
            'FROM pg_catalog.jsonb_array_elements($2) WITH ORDINALITY AS item (value, place) '
            'CROSS JOIN LATERAL pg_catalog.jsonb_populate_record(NULL::%1$I.%2$I, item.value) AS given '
            'WHERE line.parent = $1 AND line.id = given.id AND ROW(line.position%5$s) '
            'IS DISTINCT FROM ROW(item.place::integer%4$s)',
            place, part, names, taken, replace(taken, ', given.', ', line.')
        ) USING saved, given;
        EXECUTE format('SELECT count(*) FROM %I.%I WHERE parent = $1 AND id = ANY ($2)', place, part)
            INTO found USING saved, kept;
        IF found <> cardinality(kept) THEN
            RAISE EXCEPTION '%', changed USING ERRCODE = 'PT409';
        END IF;
        EXECUTE format(
            'INSERT INTO %1$I.%2$I (parent, position%3$s) SELECT $1, item.place::integer%4$s '
            'FROM pg_catalog.jsonb_array_elements($2) WITH ORDINALITY AS item (value, place) '
            'CROSS JOIN LATERAL pg_catalog.jsonb_populate_record(NULL::%1$I.%2$I, item.value) AS given '
            'WHERE given.id IS NULL ORDER BY item.place',
            place, part, names, taken
        ) USING saved, given;
    END LOOP;
    SET CONSTRAINTS ALL IMMEDIATE;
    RETURN saved;
END
$$;
GRANT EXECUTE ON FUNCTION core.save_row(regclass, text[], bigint, timestamptz, jsonb, jsonb) TO PUBLIC;
