-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.app_drafts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL UNIQUE CHECK (app ~ '^[a-z][a-z0-9]*(-[a-z0-9]+)*$' AND length(app) <= 32),
    manifest jsonb NOT NULL CHECK (jsonb_typeof(manifest) = 'object'),
    template text,
    revision integer NOT NULL DEFAULT 1,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL CHECK (updated_by <> ''),
    updated_name text
);

-- Bản nháp tự lưu liên tục nên audit log chỉ ghi lúc tạo và lúc xóa
CREATE TRIGGER audit AFTER INSERT OR DELETE ON core.app_drafts
    FOR EACH ROW EXECUTE FUNCTION core.audit();

CREATE TABLE core.app_versions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    version text NOT NULL,
    manifest jsonb NOT NULL,
    installed_at timestamptz NOT NULL DEFAULT now(),
    installed_name text
);
CREATE INDEX app_versions_app ON core.app_versions (app, id);

INSERT INTO core.app_versions (app, version, manifest, installed_at)
SELECT name, version, manifest, coalesce(applied_at, created_at) FROM core.apps
WHERE version IS NOT NULL AND manifest IS NOT NULL
ORDER BY applied_at;

CREATE FUNCTION core.keep_app_version() RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    INSERT INTO core.app_versions (app, version, manifest) VALUES (NEW.name, NEW.version, NEW.manifest);
    RETURN NULL;
END
$$;
CREATE TRIGGER keep_version AFTER UPDATE OF manifest ON core.apps
    FOR EACH ROW WHEN (NEW.manifest IS DISTINCT FROM OLD.manifest)
    EXECUTE FUNCTION core.keep_app_version();

ALTER TABLE core.app_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.app_versions ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.app_drafts TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_reads ON core.app_versions FOR SELECT TO core_service USING (true);

GRANT SELECT, INSERT, UPDATE, DELETE ON core.app_drafts TO core_service;
GRANT SELECT ON core.app_versions TO core_service;
GRANT SELECT ON core.app_models TO core_service;
