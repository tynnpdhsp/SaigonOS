-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.app_draft_files (
    draft bigint NOT NULL REFERENCES core.app_drafts (id) ON DELETE CASCADE,
    name text NOT NULL CHECK (name ~ '^(sheet|data)/[a-z0-9_-]{1,40}$'),
    content bytea NOT NULL CHECK (octet_length(content) BETWEEN 1 AND 1048576),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (draft, name)
);

ALTER TABLE core.app_draft_files ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_writes ON core.app_draft_files TO core_service
    USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON core.app_draft_files TO core_service;
