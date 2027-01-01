-- SPDX-License-Identifier: Apache-2.0
-- Giá trị của khóa chỉ nằm trong OpenBao. Bảng này ghi ai đổi khóa nào, lúc nào, thành bản số mấy
CREATE TABLE core.key_changes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    path text NOT NULL CHECK (path ~ '^[a-z]+(/[A-Za-z0-9_-]+)+$'),
    version integer NOT NULL CHECK (version > 0),
    action text NOT NULL CHECK (action IN ('set', 'reuse', 'delete', 'import')),
    changed_by text,
    changed_name text,
    changed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX key_changes_path ON core.key_changes (path, id DESC);

CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.key_changes
    FOR EACH ROW EXECUTE FUNCTION core.audit();

ALTER TABLE core.key_changes ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_reads ON core.key_changes FOR SELECT TO core_service USING (true);
CREATE POLICY core_service_adds ON core.key_changes FOR INSERT TO core_service WITH CHECK (true);
GRANT SELECT, INSERT (path, version, action, changed_by, changed_name) ON core.key_changes TO core_service;

CREATE FUNCTION core.announce_key_change() RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    PERFORM pg_notify('key_changes', '');
    RETURN NULL;
END
$$;
CREATE TRIGGER announce AFTER INSERT ON core.key_changes
    FOR EACH STATEMENT EXECUTE FUNCTION core.announce_key_change();

CREATE INDEX external_calls_last ON core.external_calls (app, service, id DESC);
