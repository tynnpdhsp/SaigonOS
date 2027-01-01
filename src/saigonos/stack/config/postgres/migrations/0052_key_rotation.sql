-- SPDX-License-Identifier: Apache-2.0
ALTER TABLE core.key_changes
    DROP CONSTRAINT key_changes_action_check,
    ADD CONSTRAINT key_changes_action_check CHECK (action IN ('set', 'reuse', 'delete', 'import', 'rotate'));

ALTER TABLE core.app_jobs
    ADD COLUMN keys text[],
    DROP CONSTRAINT app_jobs_action_check,
    ADD CONSTRAINT app_jobs_action_check CHECK (action IN ('check', 'install', 'remove', 'rotate')),
    ADD CONSTRAINT app_jobs_keys_check CHECK ((action = 'rotate') = coalesce(cardinality(keys) > 0, false));
GRANT INSERT (keys) ON core.app_jobs TO core_service;

-- Lịch tự đổi mật khẩu giữa các service
CREATE TABLE core.key_rotation (
    id boolean PRIMARY KEY DEFAULT true CHECK (id),
    every_days integer CHECK (every_days IN (30, 90, 180, 365)),
    rotated_at timestamptz NOT NULL DEFAULT now(),
    tried_at timestamptz
);
INSERT INTO core.key_rotation DEFAULT VALUES;
CREATE TRIGGER audit AFTER UPDATE OF every_days ON core.key_rotation
    FOR EACH ROW EXECUTE FUNCTION core.audit();
ALTER TABLE core.key_rotation ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_reads ON core.key_rotation FOR SELECT TO core_service USING (true);
CREATE POLICY core_service_sets ON core.key_rotation FOR UPDATE TO core_service USING (true) WITH CHECK (true);
GRANT SELECT, UPDATE (every_days, rotated_at) ON core.key_rotation TO core_service;
