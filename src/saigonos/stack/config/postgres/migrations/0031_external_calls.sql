-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.external_calls (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL,
    service text NOT NULL,
    caller text NOT NULL CHECK (caller <> ''),
    method text NOT NULL,
    path text NOT NULL,
    sent bigint NOT NULL CHECK (sent >= 0),
    received bigint NOT NULL DEFAULT 0 CHECK (received >= 0),
    status integer,
    outcome text CHECK (outcome IN ('completed', 'disconnected', 'failed')),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    CHECK ((outcome IS NULL) = (finished_at IS NULL))
);
CREATE INDEX external_calls_recent ON core.external_calls (app, service, caller, started_at);

CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.external_calls
    FOR EACH ROW EXECUTE FUNCTION core.audit();

ALTER TABLE core.external_calls ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.external_calls TO core_service
    USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE ON core.external_calls TO core_service;

CREATE OR REPLACE FUNCTION core.purge_app(app text) RETURNS boolean
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    target text := replace(app, '-', '_');
    caller text := target || '_user';
    old_role text;
BEGIN
    IF NOT EXISTS (SELECT FROM core.apps WHERE apps.name = app) THEN
        RETURN false;
    END IF;
    PERFORM pg_catalog.pg_terminate_backend(pg_stat_activity.pid)
    FROM pg_catalog.pg_stat_activity
    WHERE pg_stat_activity.usename IN (target, caller);
    DELETE FROM core.deliveries WHERE deliveries.app = purge_app.app;
    DELETE FROM core.notifications WHERE notifications.app = purge_app.app;
    DELETE FROM core.external_calls WHERE external_calls.app = purge_app.app;
    DELETE FROM core.step_runs WHERE starts_with(step_runs.function, target || '.');
    DELETE FROM core.migrations WHERE migrations.scope = app;
    EXECUTE format('DROP SCHEMA IF EXISTS %I CASCADE', target);
    FOREACH old_role IN ARRAY ARRAY[caller, target] LOOP
        IF EXISTS (SELECT FROM pg_catalog.pg_roles WHERE pg_roles.rolname = old_role) THEN
            EXECUTE format('DROP OWNED BY %I', old_role);
            EXECUTE format('DROP ROLE %I', old_role);
        END IF;
    END LOOP;
    DELETE FROM core.apps WHERE apps.name = app;
    PERFORM pg_notify('pgrst', 'reload config');
    PERFORM pg_notify('pgrst', 'reload schema');
    RETURN true;
END
$$;
