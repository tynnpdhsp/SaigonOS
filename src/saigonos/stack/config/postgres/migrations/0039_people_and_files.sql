-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.people (
    id text PRIMARY KEY,
    username text NOT NULL,
    full_name text NOT NULL,
    unit text,
    active boolean NOT NULL DEFAULT true
);
CREATE TABLE core.people_roles (
    role text NOT NULL,
    person text NOT NULL REFERENCES core.people (id) ON DELETE CASCADE,
    PRIMARY KEY (role, person)
);
CREATE INDEX people_roles_person ON core.people_roles (person);
ALTER TABLE core.people ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.people_roles ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_reads ON core.people FOR SELECT TO core_service USING (true);
CREATE POLICY core_service_reads ON core.people_roles FOR SELECT TO core_service USING (true);
GRANT SELECT ON core.people, core.people_roles TO core_service;

ALTER TABLE core.installer_state ADD COLUMN people_at timestamptz, ADD COLUMN people_error text;

CREATE FUNCTION core.plain(value text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE
SET search_path = ''
RETURN translate(
    lower(normalize(value, NFC) COLLATE "vi-x-icu"),
    'àáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ',
    'aaaaaaaaaaaaaaaaaeeeeeeeeeeeiiiiiooooooooooooooooouuuuuuuuuuuyyyyyd'
);

CREATE FUNCTION core.app_roles(app text) RETURNS text[]
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN (
    SELECT coalesce(pg_catalog.array_agg(role ->> 'name'), '{}')
    FROM core.apps, pg_catalog.jsonb_array_elements(apps.manifest -> 'roles') AS role
    WHERE apps.name = app_roles.app
);

-- Ứng dụng chỉ thấy người đang có role của chính nó
CREATE FUNCTION core.app_people(q text, of_role text, most integer DEFAULT 20)
RETURNS TABLE (id text, full_name text, unit text)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    WITH known AS (SELECT core.app_roles(core.calling_app()) AS roles)
    SELECT people.id, people.full_name, people.unit
    FROM core.people, known
    WHERE people.active
        AND EXISTS (SELECT FROM pg_catalog.unnest(known.roles) AS role WHERE core.has_role(role))
        AND EXISTS (
            SELECT FROM core.people_roles AS held
            WHERE held.person = people.id AND held.role = ANY (known.roles)
                AND (of_role IS NULL OR held.role = of_role)
        )
        AND NOT EXISTS (
            SELECT FROM pg_catalog.regexp_split_to_table(core.plain(btrim(q)), '\s+') AS word
            WHERE strpos(core.plain(people.full_name), word) = 0
        )
    ORDER BY people.full_name COLLATE "vi-x-icu", people.id
    LIMIT least(most, 1000)
$$;

CREATE FUNCTION core.person_name(person text, of_role text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN (
    SELECT people.full_name FROM core.people
    WHERE people.id = person AND people.active AND EXISTS (
        SELECT FROM core.people_roles AS held
        WHERE held.person = people.id
            AND held.role = ANY (core.app_roles(core.calling_app()))
            AND (of_role IS NULL OR held.role = of_role)
    )
);

CREATE FUNCTION core.unit_of(person text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN (SELECT people.unit FROM core.people WHERE people.id = person);

GRANT EXECUTE ON FUNCTION core.app_people(text, text, integer), core.person_name(text, text),
    core.unit_of(text), core.plain(text) TO authenticated;

CREATE TRIGGER turn BEFORE INSERT OR UPDATE OR DELETE ON core.files
    FOR EACH STATEMENT EXECUTE FUNCTION core.take_turn();

CREATE TABLE core.file_links (
    file_id uuid PRIMARY KEY REFERENCES core.files (id) ON DELETE CASCADE,
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    row_id bigint NOT NULL,
    field text NOT NULL
);
CREATE INDEX file_links_row ON core.file_links (app, table_name, row_id);
ALTER TABLE core.file_links ENABLE ROW LEVEL SECURITY;

CREATE FUNCTION core.drop_linked_file() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    DELETE FROM core.files WHERE files.id = OLD.file_id;
    RETURN NULL;
END
$$;
CREATE TRIGGER drop_file AFTER DELETE ON core.file_links
    FOR EACH ROW EXECUTE FUNCTION core.drop_linked_file();

CREATE FUNCTION core.attached(given jsonb, kept jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    entry jsonb;
    wanted uuid;
    known jsonb;
    result jsonb := '[]';
BEGIN
    IF given IS NULL OR jsonb_typeof(given) = 'null' THEN
        RETURN NULL;
    END IF;
    FOR entry IN SELECT value FROM jsonb_array_elements(given) LOOP
        wanted := coalesce(entry ->> 'id', entry #>> '{}')::uuid;
        known := (
            SELECT value FROM jsonb_array_elements(coalesce(kept, '[]'))
            WHERE value ->> 'id' = wanted::text
        );
        IF known IS NULL THEN
            SELECT jsonb_build_object('id', files.id, 'name', files.name, 'type', files.type, 'size', files.size)
            INTO known
            FROM core.files
            WHERE files.id = wanted AND files.owner = core.uid() AND files.app = core.calling_app()
                AND files.status IN ('pending_scan', 'clean')
                AND NOT EXISTS (SELECT FROM core.file_links WHERE file_links.file_id = files.id);
        END IF;
        IF known IS NULL THEN
            RAISE EXCEPTION 'File chưa tải lên xong hoặc không còn nữa. Hãy chọn lại file.'
                USING ERRCODE = 'foreign_key_violation';
        END IF;
        IF NOT result @> jsonb_build_array(known) THEN
            result := result || jsonb_build_array(known);
        END IF;
    END LOOP;
    RETURN nullif(result, '[]');
END
$$;

CREATE FUNCTION core.link_files(name text, item bigint, field text, given jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.calling_app();
BEGIN
    IF target IS NULL THEN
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

-- Hàm seen_<bảng> của ứng dụng chạy bằng role của ứng dụng nên chính sách RLS của bảng quyết định
CREATE FUNCTION core.row_seen(app text, name text, item bigint) RETURNS boolean
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    routine text := (
        SELECT format('%I.%I', apps.schema_name, 'seen_' || row_seen.name) FROM core.apps
        WHERE apps.name = row_seen.app AND apps.removed_at IS NULL
    );
    seen boolean;
BEGIN
    IF routine IS NULL OR to_regprocedure(routine || '(bigint)') IS NULL THEN
        RETURN false;
    END IF;
    EXECUTE format('SELECT %s($1)', routine) INTO seen USING item;
    RETURN coalesce(seen, false);
END
$$;

CREATE FUNCTION core.file_seen(file uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER COST 1000
SET search_path = ''
RETURN (
    SELECT core.row_seen(links.app, links.table_name, links.row_id)
    FROM core.file_links AS links WHERE links.file_id = file
);

GRANT EXECUTE ON FUNCTION core.attached(jsonb, jsonb), core.link_files(text, bigint, text, jsonb),
    core.file_seen(uuid) TO authenticated;
CREATE POLICY attached_reads ON core.files FOR SELECT TO authenticated USING (core.file_seen(id));

CREATE INDEX audit_log_item ON core.audit_log
    (table_schema, table_name, (coalesce(new_row, old_row) ->> 'id'), id);

CREATE FUNCTION core.row_history(name text, item bigint, fields text[])
RETURNS TABLE (at timestamptz, actor text, operation text, changes jsonb)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    app text := core.calling_app();
    target text := (SELECT apps.schema_name FROM core.apps WHERE apps.name = app);
    -- Ứng dụng xóa hẳn rồi cài đặt lại dùng lại các số id cũ, nên chỉ lấy từ lần thêm dòng gần nhất
    first bigint := (
        SELECT max(log.id) FROM core.audit_log AS log
        WHERE log.table_schema = target AND log.table_name = row_history.name
            AND coalesce(log.new_row, log.old_row) ->> 'id' = item::text AND log.operation = 'INSERT'
    );
BEGIN
    IF NOT core.row_seen(app, name, item) THEN
        RETURN;
    END IF;
    RETURN QUERY
    SELECT log.occurred_at, people.full_name, log.operation, changed.fields
    FROM core.audit_log AS log
    LEFT JOIN core.people ON people.id = log.actor
    CROSS JOIN LATERAL (
        SELECT jsonb_object_agg(field, jsonb_build_array(log.old_row -> field, log.new_row -> field)) AS fields
        FROM unnest(row_history.fields) AS field
        WHERE log.operation = 'UPDATE' AND log.old_row -> field IS DISTINCT FROM log.new_row -> field
    ) AS changed
    WHERE log.table_schema = target AND log.table_name = row_history.name
        AND coalesce(log.new_row, log.old_row) ->> 'id' = item::text AND log.id >= coalesce(first, 0)
        AND (log.operation <> 'UPDATE' OR changed.fields IS NOT NULL)
    ORDER BY log.id DESC
    LIMIT 200;
END
$$;
GRANT EXECUTE ON FUNCTION core.row_history(text, bigint, text[]) TO authenticated;
