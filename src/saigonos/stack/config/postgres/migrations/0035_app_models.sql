-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.app_models (
    app text PRIMARY KEY REFERENCES core.apps (name) ON DELETE CASCADE,
    entities jsonb NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.app_models
    FOR EACH ROW EXECUTE FUNCTION core.audit();

CREATE FUNCTION core.full_name() RETURNS text
LANGUAGE sql STABLE
SET search_path = ''
RETURN coalesce(
    nullif(pg_catalog.concat_ws(' ', core.claims() ->> 'family_name', core.claims() ->> 'given_name'), ''),
    core.claims() ->> 'preferred_username'
);
GRANT EXECUTE ON FUNCTION core.full_name() TO PUBLIC;

CREATE FUNCTION core.touch_row() RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END
$$;
GRANT EXECUTE ON FUNCTION core.touch_row() TO PUBLIC;

CREATE FUNCTION core.record_model(entities jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    app text;
BEGIN
    SELECT apps.name INTO app FROM core.apps WHERE apps.schema_name = session_user;
    IF app IS NULL THEN
        RAISE EXCEPTION 'Chỉ role của ứng dụng gọi được hàm core.record_model'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    INSERT INTO core.app_models (app, entities) VALUES (app, record_model.entities)
    ON CONFLICT ON CONSTRAINT app_models_pkey
        DO UPDATE SET entities = excluded.entities, updated_at = now();
END
$$;
GRANT EXECUTE ON FUNCTION core.record_model(jsonb) TO PUBLIC;
