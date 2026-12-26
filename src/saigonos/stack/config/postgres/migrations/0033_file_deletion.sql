-- SPDX-License-Identifier: Apache-2.0
ALTER TABLE core.files ADD COLUMN app text;
ALTER TABLE core.files ALTER COLUMN app SET DEFAULT core.calling_app();

CREATE TABLE core.file_deletions (
    file_id uuid PRIMARY KEY,
    deleted_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX file_deletions_due ON core.file_deletions (deleted_at, file_id);

ALTER TABLE core.file_deletions ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.file_deletions TO core_service
    USING (true) WITH CHECK (true);
GRANT SELECT, DELETE ON core.file_deletions TO core_service;

CREATE FUNCTION core.queue_file_deletion() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    INSERT INTO core.file_deletions (file_id) VALUES (OLD.id);
    RETURN NULL;
END
$$;
CREATE TRIGGER queue_deletion AFTER DELETE ON core.files
    FOR EACH ROW EXECUTE FUNCTION core.queue_file_deletion();

CREATE FUNCTION core.delete_file(file_id uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    DELETE FROM core.files
    WHERE files.id = delete_file.file_id
        AND files.owner = core.uid()
        AND files.app = core.calling_app();
    RETURN FOUND;
END
$$;

DO $$
DECLARE
    role_name text;
BEGIN
    FOR role_name IN
        SELECT pg_roles.rolname FROM core.apps, pg_catalog.pg_roles
        WHERE pg_roles.rolname IN (apps.schema_name, apps.schema_name || '_user')
    LOOP
        EXECUTE format('GRANT EXECUTE ON FUNCTION core.delete_file(uuid) TO %I', role_name);
    END LOOP;
END
$$;

CREATE OR REPLACE FUNCTION core.prepare_app(app text) RETURNS boolean
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
    target text := replace(app, '-', '_');
    caller text := target || '_user';
    known boolean := EXISTS (SELECT FROM core.apps WHERE apps.name = app);
    taken text := (
        SELECT found.name
        FROM (
            SELECT pg_roles.rolname AS name FROM pg_catalog.pg_roles
            WHERE pg_roles.rolname IN (target, caller)
            UNION ALL
            SELECT pg_namespace.nspname FROM pg_catalog.pg_namespace
            WHERE pg_namespace.nspname = target
        ) AS found
        ORDER BY found.name
        LIMIT 1
    );
    wanted record;
BEGIN
    IF NOT known AND taken IS NOT NULL THEN
        RAISE EXCEPTION 'Role hoặc schema % đã có trong cơ sở dữ liệu nhưng không do SaigonOS tạo cho ứng dụng %', taken, app
            USING ERRCODE = 'duplicate_object', HINT = 'Hãy đặt tên khác cho ứng dụng.';
    END IF;
    IF known AND NOT (
        EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = target)
        AND EXISTS (SELECT FROM pg_catalog.pg_namespace WHERE nspname = target)
    ) THEN
        RAISE EXCEPTION 'Role hoặc schema % của ứng dụng % không còn trong cơ sở dữ liệu', target, app
            USING ERRCODE = 'undefined_object';
    END IF;
    IF NOT known THEN
        INSERT INTO core.apps (name) VALUES (app);
        EXECUTE format('CREATE ROLE %I NOLOGIN', target);
        EXECUTE format('CREATE SCHEMA %I AUTHORIZATION %I', target, target);
    END IF;
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = caller) THEN
        EXECUTE format('CREATE ROLE %I NOLOGIN', caller);
    END IF;
    EXECUTE format(
        'ALTER ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD NULL',
        target
    );
    EXECUTE format(
        'ALTER ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD NULL',
        caller
    );
    EXECUTE format('ALTER SCHEMA %I OWNER TO %I', target, target);
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), target);
    EXECUTE format('GRANT USAGE ON SCHEMA core TO %I', target);
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO %I, workflow', target, caller);
    FOR wanted IN
        SELECT * FROM (VALUES
            ('authenticated', caller, true, false),
            (caller, 'authenticator', false, true),
            (caller, target, true, false)
        ) AS membership (role, member, inherit, settable)
    LOOP
        IF NOT EXISTS (
            SELECT FROM pg_catalog.pg_auth_members AS m
            WHERE m.roleid = wanted.role::regrole AND m.member = wanted.member::regrole
                AND m.inherit_option = wanted.inherit AND m.set_option = wanted.settable
        ) THEN
            EXECUTE format(
                'GRANT %I TO %I WITH INHERIT %s, SET %s',
                wanted.role, wanted.member, wanted.inherit::text, wanted.settable::text
            );
        END IF;
    END LOOP;
    EXECUTE format(
        'GRANT EXECUTE ON FUNCTION core.audit(), core.append_only(), core.run_app_sql(text), '
        'core.record_migration(text, text), core.secure_app() TO %I',
        target
    );
    EXECUTE format(
        'GRANT EXECUTE ON FUNCTION core.send_email(text, text, text, text, text), '
        'core.notify(text, text, text, text, text, boolean, boolean), core.publish(text, jsonb), '
        'core.delete_file(uuid) TO %I, %I',
        target, caller
    );
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I REVOKE EXECUTE ON ROUTINES FROM PUBLIC', target);
    RETURN NOT known;
END
$$;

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
    DELETE FROM core.files WHERE files.app = purge_app.app;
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
