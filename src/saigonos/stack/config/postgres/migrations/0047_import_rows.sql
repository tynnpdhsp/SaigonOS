-- SPDX-License-Identifier: Apache-2.0
CREATE FUNCTION core.line_keys(line jsonb) RETURNS text[]
LANGUAGE sql IMMUTABLE
SET search_path = ''
RETURN ARRAY(
    SELECT key FROM pg_catalog.jsonb_object_keys(line) AS key WHERE key NOT IN ('id', 'parent', 'position') ORDER BY key
);
GRANT EXECUTE ON FUNCTION core.line_keys(jsonb) TO PUBLIC;

-- Lần lưu chỉ đổi các dòng con thì không cần giá trị nào của dòng cha. Bảng con có trường giới hạn người xem
-- được đọc qua view, tên nằm ở sources theo cùng thứ tự với parts
DROP FUNCTION core.save_row(regclass, text[], bigint, timestamptz, jsonb, jsonb);
CREATE FUNCTION core.save_row(
    target regclass, parts text[], id bigint, seen timestamptz, data jsonb, lines jsonb, sources text[] DEFAULT NULL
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
    source text;
    given jsonb;
    kept bigint[];
    found bigint;
    keys text[];
    taken text;
BEGIN
    IF names IS NULL AND save_row.id IS NULL THEN
        RAISE EXCEPTION 'Chưa có dữ liệu để lưu' USING ERRCODE = 'invalid_parameter_value';
    END IF;
    IF save_row.id IS NULL THEN
        EXECUTE format(
            'INSERT INTO %1$s (%2$s) SELECT %2$s FROM pg_catalog.jsonb_populate_record(NULL::%1$s, $1) RETURNING id',
            target, names
        ) INTO saved USING data;
    ELSE
        IF names IS NULL THEN
            EXECUTE format('SELECT item.id FROM %s AS item WHERE item.id = $1 AND item.updated_at = $2 FOR UPDATE', target)
            INTO saved USING save_row.id, seen;
        ELSE
            EXECUTE format(
                'UPDATE %1$s AS item SET (%2$s) = (SELECT %2$s FROM pg_catalog.jsonb_populate_record(NULL::%1$s, $1)) '
                'WHERE item.id = $2 AND item.updated_at = $3 RETURNING item.id',
                target, names
            ) INTO saved USING data, save_row.id, seen;
        END IF;
        IF saved IS NULL THEN
            RAISE EXCEPTION '%', changed USING ERRCODE = 'PT409';
        END IF;
    END IF;
    FOR part, source IN SELECT * FROM unnest(parts, coalesce(sources, parts)) LOOP
        given := lines -> part;
        CONTINUE WHEN jsonb_typeof(given) IS DISTINCT FROM 'array';
        kept := ARRAY(
            SELECT (line ->> 'id')::bigint FROM jsonb_array_elements(given) AS line
            WHERE line ->> 'id' IS NOT NULL
        );
        EXECUTE format('DELETE FROM %I.%I WHERE parent = $1 AND id <> ALL ($2)', place, part)
            USING saved, kept;
        -- Mỗi dòng chỉ đổi các cột được gửi lên, vì người sửa có thể không xem được mọi cột
        FOR keys IN
            SELECT DISTINCT core.line_keys(line) FROM jsonb_array_elements(given) AS line
            WHERE line ->> 'id' IS NOT NULL
        LOOP
            SELECT coalesce(string_agg(format(', %I', key), ''), ''),
                coalesce(string_agg(format(', given.%I', key), ''), '')
            INTO names, taken FROM unnest(keys) AS key;
            EXECUTE format(
                'UPDATE %1$I.%2$I AS line SET (position%3$s) = ROW(item.place::integer%4$s) '
                'FROM pg_catalog.jsonb_array_elements($2) WITH ORDINALITY AS item (value, place) '
                'CROSS JOIN LATERAL pg_catalog.jsonb_populate_record(NULL::%1$I.%2$I, item.value) AS given '
                'JOIN %1$I.%6$I AS shown ON shown.id = given.id '
                'WHERE line.parent = $1 AND line.id = given.id AND core.line_keys(item.value) = $3 '
                'AND ROW(shown.position%5$s) IS DISTINCT FROM ROW(item.place::integer%4$s)',
                place, part, names, taken, replace(taken, ', given.', ', shown.'), source
            ) USING saved, given, keys;
        END LOOP;
        EXECUTE format('SELECT count(*) FROM %I.%I WHERE parent = $1 AND id = ANY ($2)', place, part)
            INTO found USING saved, kept;
        IF found <> cardinality(kept) THEN
            RAISE EXCEPTION '%', changed USING ERRCODE = 'PT409';
        END IF;
        SELECT coalesce(string_agg(format(', %I', key), ''), ''), coalesce(string_agg(format(', given.%I', key), ''), '')
        INTO names, taken
        FROM (
            SELECT DISTINCT unnest(core.line_keys(line)) AS key FROM jsonb_array_elements(given) AS line
            WHERE line ->> 'id' IS NULL
        ) AS found;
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

GRANT EXECUTE ON FUNCTION core.save_row(regclass, text[], bigint, timestamptz, jsonb, jsonb, text[]) TO PUBLIC;

-- Nhập nhiều dòng một lượt bằng quyền của người gọi. Mỗi dòng cùng các dòng con là một khối: lỗi thì bỏ cả khối
-- và báo lý do, các dòng khác vẫn được nhập. Dòng có cùng giá trị ở cột key thì được cập nhật
CREATE FUNCTION core.import_rows(
    target regclass, source regclass, parts text[], sources text[], keys text[], key text, items jsonb
) RETURNS jsonb
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    item jsonb;
    data jsonb;
    names text;
    found bigint;
    seen timestamptz;
    differs boolean;
    code text;
    said text;
    results jsonb := '[]';
BEGIN
    IF jsonb_typeof(items) IS DISTINCT FROM 'array' OR jsonb_array_length(items) > 500
        OR (key IS NOT NULL AND key <> ALL (keys)) THEN
        RAISE EXCEPTION 'Yêu cầu nhập dữ liệu không hợp lệ' USING ERRCODE = 'PT422';
    END IF;
    FOR item IN SELECT value FROM jsonb_array_elements(items) LOOP
        BEGIN
            SET CONSTRAINTS ALL DEFERRED;
            found := NULL;
            data := coalesce(item -> 'data', '{}');
            IF key IS NOT NULL AND item ->> 'key' IS NOT NULL THEN
                data := data - key;
                SELECT string_agg(format('row.%1$I IS DISTINCT FROM given.%1$I', name), ' OR ') INTO names
                FROM jsonb_object_keys(data) AS name;
                EXECUTE format(
                    'SELECT row.id, row.updated_at, %s FROM %6$s AS row '
                    'CROSS JOIN LATERAL pg_catalog.jsonb_populate_record(NULL::%2$s, $1) AS given '
                    'WHERE row.%3$I = %4$L::%5$s',
                    coalesce(names, 'false'), target, key, item ->> 'key', core.column_kind(target, key), source
                ) INTO found, seen, differs USING data;
            END IF;
            IF found IS NULL AND key IS NOT NULL AND item ->> 'key' IS NOT NULL AND NOT item -> 'data' ? key THEN
                RAISE EXCEPTION 'Không tìm thấy dữ liệu có giá trị này' USING ERRCODE = 'PT404';
            ELSIF found IS NULL THEN
                IF cardinality(parts) > 0 THEN
                    PERFORM core.save_row(target, parts, NULL, NULL, item -> 'data', coalesce(item -> 'lines', '{}'), sources);
                ELSE
                    -- Người chỉ có quyền thêm thì không đọc lại được dòng vừa thêm
                    SELECT string_agg(format('%I', name), ', ') INTO names FROM jsonb_object_keys(item -> 'data') AS name;
                    EXECUTE format(
                        'INSERT INTO %1$s (%2$s) SELECT %2$s FROM pg_catalog.jsonb_populate_record(NULL::%1$s, $1)',
                        target, names
                    ) USING item -> 'data';
                    SET CONSTRAINTS ALL IMMEDIATE;
                END IF;
                results := results || jsonb_build_object('done', 'added');
            ELSIF differs OR item ? 'lines' THEN
                PERFORM core.save_row(target, parts, found, seen, data, coalesce(item -> 'lines', '{}'), sources);
                results := results || jsonb_build_object('done', 'changed');
            ELSE
                results := results || jsonb_build_object('done', 'same');
            END IF;
        EXCEPTION WHEN OTHERS THEN
            GET STACKED DIAGNOSTICS code = RETURNED_SQLSTATE, said = MESSAGE_TEXT;
            results := results || jsonb_build_object('code', code, 'message', said);
        END;
    END LOOP;
    RETURN results;
END
$$;
GRANT EXECUTE ON FUNCTION core.import_rows(regclass, regclass, text[], text[], text[], text, jsonb) TO authenticated;
