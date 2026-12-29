-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.app_packages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 255),
    size bigint NOT NULL CHECK (size BETWEEN 1 AND 104857600),
    uploaded_by text NOT NULL CHECK (uploaded_by <> ''),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.app_package_parts (
    package_id uuid NOT NULL REFERENCES core.app_packages ON DELETE CASCADE,
    part integer NOT NULL CHECK (part >= 0),
    content bytea STORAGE EXTERNAL NOT NULL CHECK (length(content) BETWEEN 1 AND 1048576),
    PRIMARY KEY (package_id, part)
);

CREATE TABLE core.app_jobs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    action text NOT NULL CHECK (action IN ('check', 'install', 'remove')),
    app text CHECK (app ~ '^[a-z][a-z0-9]*(-[a-z0-9]+)*$' AND length(app) <= 32),
    package_id uuid REFERENCES core.app_packages ON DELETE SET NULL,
    status text NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'running', 'done', 'failed')),
    plan jsonb,
    lines text[] NOT NULL DEFAULT '{}',
    requested_by text NOT NULL CHECK (requested_by <> ''),
    requested_name text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    CHECK (action <> 'remove' OR app IS NOT NULL)
);
CREATE INDEX app_jobs_open ON core.app_jobs (id) WHERE status IN ('waiting', 'running');

CREATE TRIGGER audit AFTER INSERT OR UPDATE OF status OR DELETE ON core.app_jobs
    FOR EACH ROW EXECUTE FUNCTION core.audit();

-- Bảng riêng để access token không vào audit log
CREATE TABLE core.app_job_tokens (
    job_id bigint PRIMARY KEY REFERENCES core.app_jobs ON DELETE CASCADE,
    token text NOT NULL
);

CREATE TABLE core.installer_state (
    id boolean PRIMARY KEY DEFAULT true CHECK (id),
    seen_at timestamptz,
    disk_free bigint,
    disk_total bigint,
    backups jsonb NOT NULL DEFAULT '[]'
);
INSERT INTO core.installer_state DEFAULT VALUES;

ALTER TABLE core.app_packages ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.app_package_parts ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.app_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.app_job_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE core.installer_state ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.app_packages TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_writes ON core.app_package_parts TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_writes ON core.app_jobs TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_writes ON core.app_job_tokens TO core_service USING (true) WITH CHECK (true);
CREATE POLICY core_service_reads ON core.installer_state FOR SELECT TO core_service USING (true);

GRANT SELECT, INSERT (name, size, uploaded_by), DELETE ON core.app_packages TO core_service;
GRANT SELECT, INSERT ON core.app_package_parts TO core_service;
GRANT SELECT, INSERT (action, app, package_id, requested_by, requested_name) ON core.app_jobs TO core_service;
GRANT INSERT ON core.app_job_tokens TO core_service;
GRANT SELECT ON core.installer_state TO core_service;
GRANT SELECT (title, version, created_at, removed_at) ON core.apps TO core_service;

CREATE FUNCTION core.announce_app_job() RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    PERFORM pg_notify('app_jobs', '');
    RETURN NULL;
END
$$;
CREATE TRIGGER announce AFTER INSERT ON core.app_jobs
    FOR EACH STATEMENT EXECUTE FUNCTION core.announce_app_job();
