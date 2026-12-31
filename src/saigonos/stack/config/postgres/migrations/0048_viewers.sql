-- SPDX-License-Identifier: Apache-2.0
-- Tham số của trigger là câu báo lỗi rồi tới các role được xem trường. Người khác không ghi đè được, để không dò
-- được giá trị bằng cách thử
CREATE FUNCTION core.only_viewers() RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    IF core.uid() IS NULL OR coalesce(current_setting('saigonos.acting', true), '') <> ''
        OR coalesce(current_setting('saigonos.recalculating', true), '') <> ''
        OR EXISTS (SELECT FROM unnest(TG_ARGV[1:]) AS role WHERE core.has_role(role)) THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION '%', TG_ARGV[0] USING ERRCODE = 'insufficient_privilege';
END
$$;
GRANT EXECUTE ON FUNCTION core.only_viewers() TO authenticated;

CREATE FUNCTION core.field_seen(app text, name text, field text) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN coalesce((
    SELECT bool_or(core.has_role(role))
    FROM core.app_models AS models
    CROSS JOIN LATERAL pg_catalog.jsonb_array_elements(models.entities) AS item
    CROSS JOIN LATERAL pg_catalog.jsonb_array_elements(
        (item #> '{entity,fields}') || coalesce(item -> 'hidden_fields', '[]')
    ) AS known
    CROSS JOIN LATERAL pg_catalog.jsonb_array_elements_text(known -> 'viewers') AS role
    WHERE models.app = field_seen.app AND item #>> '{entity,name}' = field_seen.name AND known ->> 'name' = field
), true);

CREATE OR REPLACE FUNCTION core.file_seen(file uuid) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER COST 1000
SET search_path = ''
RETURN (
    SELECT core.row_seen(links.app, links.table_name, links.row_id)
        AND core.field_seen(links.app, links.table_name, links.field)
    FROM core.file_links AS links WHERE links.file_id = file
);
