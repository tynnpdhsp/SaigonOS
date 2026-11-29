-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.file_shares (
    file_id uuid NOT NULL REFERENCES core.files (id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('user', 'role')),
    target text NOT NULL CHECK (target <> ''),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (file_id, kind, target)
);
CREATE INDEX file_shares_target ON core.file_shares (kind, target);

CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.file_shares
    FOR EACH ROW EXECUTE FUNCTION core.audit();

ALTER TABLE core.file_shares ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.file_shares TO core_service
    USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, DELETE ON core.file_shares TO core_service;

-- Policy gọi hàm này một lần cho cả câu truy vấn, vì mỗi lần đọc claims phải tính lại HMAC
CREATE FUNCTION core.shared_files() RETURNS uuid[]
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
RETURN (
    SELECT coalesce(pg_catalog.array_agg(DISTINCT file_shares.file_id), '{}')
    FROM core.file_shares, (SELECT core.claims() AS claims) AS caller
    WHERE (file_shares.kind = 'user' AND file_shares.target = caller.claims ->> 'sub')
        OR (file_shares.kind = 'role'
            AND (caller.claims -> 'realm_access' -> 'roles') ? file_shares.target)
);
REVOKE EXECUTE ON FUNCTION core.shared_files() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION core.shared_files() TO authenticated, core_service;

ALTER POLICY owner_reads ON core.files USING (owner = (SELECT core.uid()));
CREATE POLICY shared_reads ON core.files FOR SELECT TO authenticated
    USING (id = ANY ((SELECT core.shared_files())::uuid[]));
