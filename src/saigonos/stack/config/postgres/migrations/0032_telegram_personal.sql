-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.telegram_links (
    sub text PRIMARY KEY CHECK (sub ~ '^[A-Za-z0-9_.-]{1,249}$'),
    chat_id bigint NOT NULL UNIQUE CHECK (chat_id > 0),
    telegram_name text NOT NULL CHECK (length(telegram_name) BETWEEN 1 AND 300),
    linked_at timestamptz NOT NULL DEFAULT now()
);

CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.telegram_links
    FOR EACH ROW EXECUTE FUNCTION core.audit();

ALTER TABLE core.telegram_links ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.telegram_links TO core_service
    USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON core.telegram_links TO core_service;

CREATE TABLE core.telegram_codes (
    code_hash bytea PRIMARY KEY CHECK (length(code_hash) = 32),
    sub text NOT NULL CHECK (sub ~ '^[A-Za-z0-9_.-]{1,249}$'),
    account text NOT NULL CHECK (length(account) BETWEEN 1 AND 300),
    expires_at timestamptz NOT NULL
);
CREATE INDEX telegram_codes_sub ON core.telegram_codes (sub);

ALTER TABLE core.telegram_codes ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.telegram_codes TO core_service
    USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, DELETE ON core.telegram_codes TO core_service;

CREATE TABLE core.telegram_receiver (
    id boolean PRIMARY KEY DEFAULT true CHECK (id),
    next_offset bigint NOT NULL DEFAULT 0 CHECK (next_offset >= 0),
    status text CHECK (status IN ('ok', 'conflict', 'error')),
    error text,
    checked_at timestamptz
);
INSERT INTO core.telegram_receiver DEFAULT VALUES;

ALTER TABLE core.telegram_receiver ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.telegram_receiver TO core_service
    USING (true) WITH CHECK (true);
GRANT SELECT, UPDATE ON core.telegram_receiver TO core_service;

ALTER TABLE core.deliveries
    DROP CONSTRAINT deliveries_channel,
    DROP CONSTRAINT deliveries_dedup,
    ADD COLUMN recipient text,
    ADD CONSTRAINT deliveries_channel CHECK (channel IN ('telegram', 'telegram_personal', 'email')),
    ADD CONSTRAINT deliveries_recipient
        CHECK ((recipient IS NOT NULL) = (channel = 'telegram_personal')),
    ADD CONSTRAINT deliveries_dedup
        UNIQUE NULLS NOT DISTINCT (app, channel, address, recipient, dedup_key);

DROP FUNCTION core.notify(text, text, text, text, text, boolean);
CREATE FUNCTION core.notify(
    recipient text,
    dedup_key text,
    title text,
    body text DEFAULT NULL,
    link text DEFAULT NULL,
    telegram boolean DEFAULT false,
    telegram_personal boolean DEFAULT false
) RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    notification core.notifications;
    sender text := core.calling_app();
BEGIN
    IF recipient IS NULL OR recipient !~ '^[A-Za-z0-9_.-]{1,249}$' THEN
        RAISE EXCEPTION 'Người nhận % không hợp lệ', coalesce(quote_literal(recipient), 'NULL')
            USING
                ERRCODE = 'invalid_parameter_value',
                HINT = 'Người nhận là claim sub trong access token của người nhận. Giá trị này dài '
                    'tối đa 249 ký tự và chỉ gồm chữ cái không dấu, chữ số và các dấu _ . -';
    END IF;
    PERFORM core.check_message(dedup_key, title, body, link);
    INSERT INTO core.notifications AS n (app, recipient, dedup_key, title, body, link)
    VALUES (sender, recipient, dedup_key, title, body, link)
    ON CONFLICT ON CONSTRAINT notifications_dedup DO NOTHING
    RETURNING n.* INTO notification;
    IF NOT FOUND THEN
        SELECT n.id INTO STRICT notification.id
        FROM core.notifications AS n
        WHERE n.app IS NOT DISTINCT FROM sender
            AND n.recipient = notify.recipient
            AND n.dedup_key = notify.dedup_key;
        RETURN notification.id;
    END IF;
    PERFORM core.publish(
        CASE WHEN sender IS NULL THEN 'user:#' ELSE 'user:' || sender || '.' END || recipient,
        jsonb_build_object('notification', jsonb_build_object(
            'id', notification.id,
            'title', notification.title,
            'body', notification.body,
            'link', notification.link,
            'created_at',
                to_char(notification.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
            'read_at', NULL
        ))
    );
    IF telegram THEN
        INSERT INTO core.deliveries (app, channel, dedup_key, notification_id, title, body, link)
        VALUES (
            sender,
            'telegram',
            notification.dedup_key,
            notification.id,
            notification.title,
            notification.body,
            notification.link
        )
        ON CONFLICT ON CONSTRAINT deliveries_dedup DO NOTHING;
    END IF;
    IF telegram_personal AND EXISTS (
        SELECT FROM core.telegram_links WHERE telegram_links.sub = notification.recipient
    ) THEN
        INSERT INTO core.deliveries (
            app, channel, recipient, dedup_key, notification_id, title, body, link
        )
        VALUES (
            sender,
            'telegram_personal',
            notification.recipient,
            notification.dedup_key,
            notification.id,
            notification.title,
            notification.body,
            notification.link
        )
        ON CONFLICT ON CONSTRAINT deliveries_dedup DO NOTHING;
    END IF;
    RETURN notification.id;
END
$$;
GRANT EXECUTE ON FUNCTION core.notify(text, text, text, text, text, boolean, boolean) TO workflow;

DO $$
DECLARE
    role_name text;
BEGIN
    FOR role_name IN
        SELECT pg_roles.rolname FROM core.apps, pg_catalog.pg_roles
        WHERE pg_roles.rolname IN (apps.schema_name, apps.schema_name || '_user')
    LOOP
        EXECUTE format(
            'GRANT EXECUTE ON FUNCTION core.notify(text, text, text, text, text, boolean, boolean) '
            'TO %I',
            role_name
        );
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
        'core.notify(text, text, text, text, text, boolean, boolean), core.publish(text, jsonb) '
        'TO %I, %I',
        target, caller
    );
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I REVOKE EXECUTE ON ROUTINES FROM PUBLIC', target);
    RETURN NOT known;
END
$$;
