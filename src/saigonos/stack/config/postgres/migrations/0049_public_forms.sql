-- SPDX-License-Identifier: Apache-2.0
-- Mỗi lần mở trang biểu mẫu nhận một vé dùng cho một lần gửi. Vé chỉ được ghi lại khi người gửi tải file lên
-- hoặc gửi biểu mẫu. sender là mã băm của địa chỉ mạng, đổi khóa mỗi ngày
CREATE TABLE core.public_tickets (
    nonce text PRIMARY KEY,
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    sender text NOT NULL,
    opened_at timestamptz NOT NULL DEFAULT now(),
    sent_at timestamptz
);
CREATE INDEX public_tickets_sender ON core.public_tickets (app, sender, opened_at);
CREATE INDEX public_tickets_opened ON core.public_tickets (opened_at);
ALTER TABLE core.public_tickets ENABLE ROW LEVEL SECURITY;

-- Mã tra cứu chỉ được lưu dưới dạng băm
CREATE TABLE core.public_receipts (
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    row_id bigint NOT NULL,
    code_hash text NOT NULL,
    PRIMARY KEY (app, table_name, row_id),
    CONSTRAINT public_receipts_code UNIQUE (app, table_name, code_hash)
);
ALTER TABLE core.public_receipts ENABLE ROW LEVEL SECURITY;

ALTER TABLE core.files
    ALTER COLUMN owner DROP NOT NULL,
    ADD COLUMN ticket text,
    ADD CONSTRAINT files_sender_check CHECK ((owner IS NULL) = (ticket IS NOT NULL));
CREATE INDEX files_ticket ON core.files (ticket) WHERE ticket IS NOT NULL;

CREATE FUNCTION core.open_ticket(name text, nonce text, sender text, most integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
#variable_conflict use_variable
DECLARE
    target text := core.calling_app();
    lately integer;
    today integer;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(target || sender, 0));
    IF EXISTS (SELECT FROM core.public_tickets AS known WHERE known.nonce = nonce) THEN
        RETURN;
    END IF;
    SELECT count(*) FILTER (WHERE known.opened_at > now() - interval '10 minutes'), count(*) INTO lately, today
    FROM core.public_tickets AS known
    WHERE known.app = target AND known.sender = sender AND known.opened_at > now() - interval '1 day';
    IF lately >= most OR today >= most * 10 THEN
        RAISE EXCEPTION 'Địa chỉ mạng này đã gửi quá nhiều lần. Hãy thử lại %.',
            CASE WHEN today >= most * 10 THEN 'vào ngày mai' ELSE 'sau 10 phút' END
            USING ERRCODE = 'PT429';
    END IF;
    INSERT INTO core.public_tickets (nonce, app, table_name, sender) VALUES (nonce, target, name, sender);
END
$$;

-- Trả về NULL khi vé đã được dùng để gửi, vì người gửi có thể gửi lại khi không nhận được câu trả lời trước
CREATE FUNCTION core.send_public(name text, nonce text, code_hash text, data jsonb) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
#variable_conflict use_variable
DECLARE
    target text := core.calling_app();
    sent timestamptz;
    saved bigint;
BEGIN
    SELECT known.sent_at INTO STRICT sent FROM core.public_tickets AS known
    WHERE known.nonce = nonce AND known.app = target AND known.table_name = name FOR UPDATE;
    IF sent IS NOT NULL THEN
        RETURN NULL;
    END IF;
    PERFORM set_config('saigonos.ticket', nonce, true);
    EXECUTE format('SELECT %I.%I($1)', replace(target, '-', '_'), 'send_' || name) INTO saved USING data;
    SET CONSTRAINTS ALL IMMEDIATE;
    PERFORM set_config('saigonos.ticket', '', true);
    UPDATE core.public_tickets AS known SET sent_at = now() WHERE known.nonce = nonce;
    IF code_hash IS NOT NULL THEN
        INSERT INTO core.public_receipts (app, table_name, row_id, code_hash) VALUES (target, name, saved, code_hash);
    END IF;
    RETURN saved;
END
$$;

CREATE FUNCTION core.public_result(name text, code_hash text) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
#variable_conflict use_variable
DECLARE
    target text := core.calling_app();
    item bigint := (
        SELECT known.row_id FROM core.public_receipts AS known
        WHERE known.app = target AND known.table_name = name AND known.code_hash = code_hash
    );
    found jsonb;
BEGIN
    IF item IS NOT NULL THEN
        EXECUTE format('SELECT %I.%I($1)', replace(target, '-', '_'), 'result_' || name) INTO found USING item;
    END IF;
    RETURN found;
END
$$;

-- File tải lên mà không gửi biểu mẫu thì được xóa sau 3 giờ
CREATE FUNCTION core.drop_unsent() RETURNS void
LANGUAGE sql VOLATILE SECURITY DEFINER
SET search_path = ''
AS $$
    DELETE FROM core.files
    WHERE files.ticket IS NOT NULL AND files.created_at < now() - interval '3 hours'
        AND NOT EXISTS (SELECT FROM core.file_links AS links WHERE links.file_id = files.id);
    DELETE FROM core.public_tickets AS known WHERE known.opened_at < now() - interval '1 day'
$$;
GRANT EXECUTE ON FUNCTION core.open_ticket(text, text, text, integer), core.send_public(text, text, text, jsonb),
    core.public_result(text, text), core.drop_unsent() TO core_service;

CREATE OR REPLACE FUNCTION core.attached(given jsonb, kept jsonb) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    entry jsonb;
    wanted uuid;
    known jsonb;
    result jsonb := '[]';
BEGIN
    IF given IS NULL OR jsonb_typeof(given) = 'null' THEN
        RETURN NULL;
    END IF;
    FOR entry IN SELECT value FROM jsonb_array_elements(given) LOOP
        wanted := coalesce(entry ->> 'id', entry #>> '{}')::uuid;
        known := (
            SELECT value FROM jsonb_array_elements(coalesce(kept, '[]'))
            WHERE value ->> 'id' = wanted::text
        );
        IF known IS NULL THEN
            SELECT jsonb_build_object('id', files.id, 'name', files.name, 'type', files.type, 'size', files.size)
            INTO known
            FROM core.files
            WHERE files.id = wanted AND files.app = core.calling_app()
                AND (files.owner = core.uid() OR files.ticket = nullif(current_setting('saigonos.ticket', true), ''))
                AND files.status IN ('pending_scan', 'clean')
                AND NOT EXISTS (SELECT FROM core.file_links WHERE file_links.file_id = files.id);
        END IF;
        IF known IS NULL THEN
            RAISE EXCEPTION 'File chưa tải lên xong hoặc không còn nữa. Hãy chọn lại file.'
                USING ERRCODE = 'foreign_key_violation';
        END IF;
        IF NOT result @> jsonb_build_array(known) THEN
            result := result || jsonb_build_array(known);
        END IF;
    END LOOP;
    RETURN nullif(result, '[]');
END
$$;

CREATE OR REPLACE FUNCTION core.forget(target text, name text, item bigint) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    DELETE FROM core.row_steps AS steps
    WHERE steps.app = target AND steps.table_name = name AND steps.row_id = item;
    DELETE FROM core.delegations AS given
    WHERE given.app = target AND given.table_name = name AND given.row_id = item;
    DELETE FROM core.row_comments AS said
    WHERE said.app = target AND said.table_name = name AND said.row_id = item;
    DELETE FROM core.file_links AS links
    WHERE links.app = target AND links.table_name = name AND links.row_id = item;
    DELETE FROM core.public_receipts AS known
    WHERE known.app = target AND known.table_name = name AND known.row_id = item;
END
$$;
