-- SPDX-License-Identifier: Apache-2.0
CREATE FUNCTION core.column_kind(source regclass, name text) RETURNS text
LANGUAGE plpgsql STABLE
SET search_path = ''
AS $$
DECLARE
    found text := (
        SELECT pg_catalog.format_type(columns.atttypid, NULL)
        FROM pg_catalog.pg_attribute AS columns
        WHERE columns.attrelid = source AND columns.attname = name AND columns.attnum > 0
            AND NOT columns.attisdropped
    );
BEGIN
    IF found IS NULL THEN
        RAISE EXCEPTION 'Không có trường %', coalesce(name, '') USING ERRCODE = 'PT422';
    END IF;
    RETURN found;
END
$$;

CREATE FUNCTION core.figures_filter(source regclass, item jsonb) RETURNS text
LANGUAGE plpgsql STABLE
SET search_path = ''
AS $$
DECLARE
    kind text := core.column_kind(source, item ->> 'field');
    cell text := pg_catalog.format('row.%I', item ->> 'field');
    op text := item ->> 'op';
    value text := item ->> 'value';
    many boolean := kind LIKE '%[]';
    sign text := CASE op WHEN 'lt' THEN '<' WHEN 'lte' THEN '<=' WHEN 'gt' THEN '>' WHEN 'gte' THEN '>=' END;
BEGIN
    IF op = 'null' THEN
        RETURN cell || ' IS NULL';
    ELSIF op = 'set' THEN
        RETURN cell || ' IS NOT NULL';
    ELSIF value IS NULL OR kind = 'jsonb' THEN
        RAISE EXCEPTION 'Điều kiện lọc không hợp lệ' USING ERRCODE = 'PT422';
    ELSIF op IN ('in', 'out') THEN
        RETURN pg_catalog.format(
            CASE WHEN many THEN '%scoalesce(%s && %L::text[], false)' ELSE '%scoalesce(%s::text = ANY (%L::text[]), false)' END,
            CASE op WHEN 'out' THEN 'NOT ' END, cell,
            ARRAY(SELECT pg_catalog.jsonb_array_elements_text(item -> 'value'))
        );
    ELSIF many THEN
        RETURN pg_catalog.format(
            CASE op WHEN 'eq' THEN '%L = ANY (%s)' WHEN 'neq' THEN 'NOT coalesce(%L = ANY (%s), false)' END,
            value, cell
        );
    ELSIF op = 'eq' THEN
        RETURN pg_catalog.format('%s = %L::%s', cell, value, kind);
    ELSIF op = 'neq' THEN
        RETURN pg_catalog.format('%s IS DISTINCT FROM %L::%s', cell, value, kind);
    END IF;
    RETURN pg_catalog.format('%s %s %L::%s', cell, sign, value, kind);
END
$$;

-- Tính bằng quyền của người gọi, nên Row-Level Security và quyền trên cột tự lọc
CREATE FUNCTION core.figures(source regclass, ask jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE
SET search_path = ''
AS $$
DECLARE
    item jsonb;
    cell text;
    kind text;
    each text;
    limits text[] := '{true}';
    sides text[] := '{}';
    found jsonb;
BEGIN
    FOR item IN SELECT jsonb_array_elements(coalesce(ask -> 'where', '[]')) LOOP
        limits := limits || core.figures_filter(source, item);
    END LOOP;
    FOR cell IN SELECT jsonb_array_elements_text(coalesce(ask -> 'words', '[]')) LOOP
        limits := limits || format('row.search_text LIKE %L', '%' || regexp_replace(cell, '([\\%_])', '\\\1', 'g') || '%');
    END LOOP;
    FOR item IN SELECT jsonb_array_elements(coalesce(ask -> 'by', '[]')) LOOP
        kind := core.column_kind(source, item ->> 'field');
        cell := format('row.%I', item ->> 'field');
        each := item ->> 'each';
        IF each IS NOT NULL THEN
            IF each NOT IN ('day', 'week', 'month', 'quarter', 'year')
                OR kind NOT IN ('date', 'timestamp with time zone') THEN
                RAISE EXCEPTION 'Cách gom nhóm không hợp lệ' USING ERRCODE = 'PT422';
            ELSIF kind = 'date' THEN
                cell := format('date_trunc(%L, %s::timestamp)::date', each, cell);
            ELSE
                cell := format('date_trunc(%L, %s AT TIME ZONE %L)::date', each, cell, core.system_timezone());
            END IF;
        END IF;
        sides := sides || cell;
    END LOOP;
    SELECT array_agg(
        CASE part ->> 'take'
            WHEN 'count' THEN 'count(*)'
            ELSE format('%I(row.%I)', part ->> 'take', part ->> 'field')
        END ORDER BY place
    ) INTO cell
    FROM jsonb_array_elements(ask -> 'take') WITH ORDINALITY AS parts (part, place)
    WHERE part ->> 'take' IN ('count', 'sum', 'avg', 'min', 'max')
        AND core.column_kind(source, coalesce(part ->> 'field', 'id')) IS NOT NULL;
    IF cell IS NULL THEN
        RAISE EXCEPTION 'Thiếu cách tính' USING ERRCODE = 'PT422';
    END IF;
    EXECUTE format(
        'SELECT jsonb_agg(found.cells) FROM (SELECT jsonb_build_array(%s) AS cells FROM %s AS row WHERE %s%s LIMIT 5000) AS found',
        array_to_string(sides || cell::text[], ', '), source, array_to_string(limits, ' AND '),
        CASE WHEN cardinality(sides) > 0
            THEN format(' GROUP BY %1$s ORDER BY %1$s', array_to_string(sides, ', ')) ELSE '' END
    ) INTO found;
    RETURN coalesce(found, '[]');
END
$$;
GRANT EXECUTE ON FUNCTION core.column_kind(regclass, text), core.figures_filter(regclass, jsonb),
    core.figures(regclass, jsonb) TO authenticated;

-- Cột, cách sắp xếp và bộ lọc mà mỗi người lưu cho từng màn hình
CREATE TABLE core.screen_settings (
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    person text NOT NULL,
    place text NOT NULL CHECK (length(place) BETWEEN 1 AND 60),
    settings jsonb NOT NULL CHECK (
        jsonb_typeof(settings) = 'object' AND octet_length(settings::text) <= 20000
    ),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (app, person, place)
);
ALTER TABLE core.screen_settings ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION core.my_screens() RETURNS jsonb
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT coalesce(jsonb_object_agg(kept.place, kept.settings), '{}')
    FROM core.screen_settings AS kept
    WHERE kept.app = core.app_in_use() AND kept.person = core.uid()
$$;

CREATE FUNCTION core.keep_screen(place text, settings jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
#variable_conflict use_variable
DECLARE
    target text := core.app_in_use();
BEGIN
    IF settings = '{}' THEN
        DELETE FROM core.screen_settings AS kept
        WHERE kept.app = target AND kept.person = core.uid() AND kept.place = place;
        RETURN;
    END IF;
    INSERT INTO core.screen_settings AS kept (app, person, place, settings)
    VALUES (target, core.uid(), place, settings)
    ON CONFLICT ON CONSTRAINT screen_settings_pkey
    DO UPDATE SET settings = excluded.settings, updated_at = now();
END
$$;
GRANT EXECUTE ON FUNCTION core.my_screens(), core.keep_screen(text, jsonb) TO authenticated;

-- Phần {number:2:year} đếm lại mỗi năm dù mã không ghi năm, như số văn bản của một cơ quan
CREATE OR REPLACE FUNCTION core.next_code(counter text, pattern text, at timestamptz) RETURNS text
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    day timestamp := at AT TIME ZONE core.system_timezone();
    digits integer := substring(pattern FROM '\{number:([1-9])')::integer;
    number text;
BEGIN
    INSERT INTO core.app_counters AS counters (schema_name, counter, period, last)
    VALUES (
        current_user,
        next_code.counter,
        CASE
            WHEN strpos(pattern, '{month}') > 0 THEN to_char(day, 'YYYY-MM')
            WHEN strpos(pattern, '{year}') > 0 OR strpos(pattern, ':year}') > 0 THEN to_char(day, 'YYYY')
            ELSE ''
        END,
        1
    )
    ON CONFLICT ON CONSTRAINT app_counters_pkey DO UPDATE SET last = counters.last + 1
    RETURNING counters.last::text INTO number;
    number := lpad(number, greatest(digits, length(number)), '0');
    RETURN replace(
        replace(regexp_replace(pattern, '\{number:[1-9](:year)?\}', number), '{year}', to_char(day, 'YYYY')),
        '{month}', to_char(day, 'MM')
    );
END
$$;

-- Người gọi chỉ thấy ứng dụng có giao diện mà họ có vai trò, không cần vai trò đó trong access token
CREATE FUNCTION core.my_apps() RETURNS TABLE (name text, title text, color text, logo boolean)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT apps.name, apps.title, apps.manifest ->> 'color',
        apps.manifest ? 'logo' AND NOT apps.manifest ? 'ui'
    FROM core.apps
    WHERE apps.applied_at IS NOT NULL AND apps.manifest ?| '{ui,entities}' AND EXISTS (
        SELECT FROM core.people_roles AS held
        WHERE held.person = core.uid() AND held.role = ANY (core.app_roles(apps.name))
    )
    ORDER BY apps.title COLLATE "vi-x-icu", apps.name
$$;
GRANT EXECUTE ON FUNCTION core.my_apps() TO authenticated;

ALTER TABLE core.app_draft_files
    DROP CONSTRAINT app_draft_files_name_check,
    ADD CONSTRAINT app_draft_files_name_check
        CHECK (name ~ '^((sheet|data)/[a-z0-9_-]{1,40}|logo/logo-[0-9a-f]{12}\.(png|jpg|webp|svg))$');
