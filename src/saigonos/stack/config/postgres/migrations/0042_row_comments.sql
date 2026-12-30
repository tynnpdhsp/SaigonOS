-- SPDX-License-Identifier: Apache-2.0
CREATE TABLE core.row_comments (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app text NOT NULL REFERENCES core.apps (name) ON DELETE CASCADE,
    table_name text NOT NULL,
    row_id bigint NOT NULL,
    author text NOT NULL,
    body text NOT NULL CHECK (btrim(body) <> '' AND length(body) <= 4000),
    mentions text[] NOT NULL DEFAULT '{}' CHECK (cardinality(mentions) <= 20),
    files jsonb CHECK (jsonb_array_length(files) <= 10),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX row_comments_row ON core.row_comments (app, table_name, row_id, id);
ALTER TABLE core.row_comments ENABLE ROW LEVEL SECURITY;
CREATE TRIGGER audit AFTER INSERT OR UPDATE OR DELETE ON core.row_comments
    FOR EACH ROW EXECUTE FUNCTION core.audit();

CREATE FUNCTION core.app_in_use() RETURNS text
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    found text := core.calling_app();
BEGIN
    IF found IS NULL OR core.uid() IS NULL OR NOT EXISTS (
        SELECT FROM pg_catalog.unnest(core.app_roles(found)) AS role WHERE core.has_role(role)
    ) THEN
        RAISE EXCEPTION 'Chỉ người dùng của ứng dụng dùng được chức năng này' USING ERRCODE = 'PT403';
    END IF;
    RETURN found;
END
$$;

CREATE FUNCTION core.commented_row(name text, item bigint) RETURNS text
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.app_in_use();
BEGIN
    IF NOT core.row_seen(target, name, item) THEN
        RAISE EXCEPTION 'Không tìm thấy dữ liệu này' USING ERRCODE = 'PT404';
    ELSIF NOT EXISTS (
        SELECT FROM core.apps, pg_catalog.jsonb_array_elements(apps.manifest -> 'entities') AS entity
        WHERE apps.name = target AND entity ->> 'name' = commented_row.name
            AND (entity ->> 'comments')::boolean
    ) THEN
        RAISE EXCEPTION 'Bảng này không dùng phần trao đổi' USING ERRCODE = 'PT404';
    END IF;
    RETURN target;
END
$$;

CREATE FUNCTION core.comments_of(name text, item bigint)
RETURNS TABLE (
    id bigint, author text, author_name text, mine boolean, body text, mentions jsonb, files jsonb,
    created_at timestamptz
)
LANGUAGE plpgsql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.commented_row(name, item);
BEGIN
    RETURN QUERY
    SELECT said.id, said.author, people.full_name, said.author = core.uid(), said.body, (
        SELECT coalesce(jsonb_agg(jsonb_build_object('id', named.id, 'full_name', named.full_name)), '[]')
        FROM core.names_of(said.mentions) AS named
    ), coalesce(said.files, '[]'), said.created_at
    FROM core.row_comments AS said LEFT JOIN core.people ON people.id = said.author
    WHERE said.app = target AND said.table_name = comments_of.name AND said.row_id = item
    ORDER BY said.id;
END
$$;

CREATE FUNCTION core.comment_on_row(
    name text, item bigint, body text, mentions text[], files jsonb
) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.commented_row(name, item);
    known text[];
    kept jsonb;
    made bigint;
    owner text;
    said text := btrim(body);
    author text := (SELECT people.full_name FROM core.people WHERE people.id = core.uid());
BEGIN
    IF said = '' OR length(said) > 4000 THEN
        RAISE EXCEPTION 'Nội dung trao đổi dài từ 1 đến 4.000 ký tự' USING ERRCODE = 'PT422';
    END IF;
    PERFORM core.wait_turn();
    known := ARRAY(
        SELECT member.id FROM core.crew() AS member
        WHERE member.id = ANY (mentions) AND member.id <> core.uid()
    );
    kept := core.attached(files, NULL);
    INSERT INTO core.row_comments (app, table_name, row_id, author, body, mentions, files)
    VALUES (target, name, item, core.uid(), said, known, kept)
    RETURNING id INTO made;
    PERFORM core.link_files(name, item, 'comment.' || made, kept);
    EXECUTE format('SELECT owner FROM %I.%I WHERE id = $1', replace(target, '-', '_'), name)
        INTO owner USING item;
    PERFORM core.tell(
        known, 'comment.' || made, coalesce(author, 'Có người') || ' nhắc tới bạn trong một trao đổi',
        said, core.row_link(name, item)
    );
    IF owner <> ALL (known) THEN
        PERFORM core.tell(
            ARRAY[owner], 'comment.' || made, coalesce(author, 'Có người') || ' trao đổi ở dữ liệu của bạn',
            said, core.row_link(name, item)
        );
    END IF;
    RETURN made;
END
$$;

CREATE FUNCTION core.drop_comment(comment bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.app_in_use();
    gone core.row_comments;
BEGIN
    PERFORM core.wait_turn();
    DELETE FROM core.row_comments AS said
    WHERE said.id = comment AND said.app = target AND said.author = core.uid()
    RETURNING said.* INTO gone;
    IF NOT FOUND THEN
        RETURN false;
    END IF;
    PERFORM core.link_files(gone.table_name, gone.row_id, 'comment.' || gone.id, NULL);
    RETURN true;
END
$$;

CREATE OR REPLACE FUNCTION core.forget_row() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := (SELECT apps.name FROM core.apps WHERE apps.schema_name = TG_TABLE_SCHEMA);
BEGIN
    DELETE FROM core.row_steps AS steps
    WHERE steps.app = target AND steps.table_name = TG_TABLE_NAME AND steps.row_id = OLD.id;
    DELETE FROM core.delegations AS given
    WHERE given.app = target AND given.table_name = TG_TABLE_NAME AND given.row_id = OLD.id;
    DELETE FROM core.row_comments AS said
    WHERE said.app = target AND said.table_name = TG_TABLE_NAME AND said.row_id = OLD.id;
    DELETE FROM core.file_links AS links
    WHERE links.app = target AND links.table_name = TG_TABLE_NAME AND links.row_id = OLD.id
        AND starts_with(links.field, 'comment.');
    RETURN NULL;
END
$$;

CREATE FUNCTION core.my_delegations()
RETURNS TABLE (
    id bigint, giver text, giver_name text, receiver text, receiver_name text, from_day date,
    to_day date, note text, given boolean, active boolean
)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT given.id, given.giver, one.full_name, given.receiver, other.full_name, given.from_day,
        given.to_day, given.note, given.giver = core.uid(), given.from_day <= core.today()
    FROM core.delegations AS given
    LEFT JOIN core.people AS one ON one.id = given.giver
    LEFT JOIN core.people AS other ON other.id = given.receiver
    WHERE given.app = core.app_in_use() AND core.uid() IN (given.giver, given.receiver)
        AND given.row_id IS NULL AND given.ended_at IS NULL AND given.to_day >= core.today()
    ORDER BY given.from_day, given.id
$$;

CREATE FUNCTION core.delegate(receiver text, from_day date, to_day date, note text) RETURNS bigint
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    target text := core.app_in_use();
    made bigint;
    giver_name text := (SELECT people.full_name FROM core.people WHERE people.id = core.uid());
BEGIN
    IF receiver = core.uid() OR NOT EXISTS (SELECT FROM core.crew() AS member WHERE member.id = receiver) THEN
        RAISE EXCEPTION 'Hãy chọn một người dùng khác của ứng dụng' USING ERRCODE = 'PT422';
    ELSIF from_day < core.today() OR to_day < from_day OR to_day > from_day + 366 THEN
        RAISE EXCEPTION 'Khoảng ngày ủy quyền bắt đầu từ hôm nay trở đi và dài tối đa một năm'
            USING ERRCODE = 'PT422';
    ELSIF EXISTS (
        SELECT FROM core.delegations AS given
        WHERE given.app = target AND given.giver = core.uid() AND given.receiver = delegate.receiver
            AND given.row_id IS NULL AND given.ended_at IS NULL
            AND given.from_day <= delegate.to_day AND given.to_day >= delegate.from_day
    ) THEN
        RAISE EXCEPTION 'Bạn đã ủy quyền cho người này trong khoảng ngày trên' USING ERRCODE = 'PT409';
    END IF;
    INSERT INTO core.delegations (app, giver, receiver, from_day, to_day, note)
    VALUES (target, core.uid(), receiver, from_day, to_day, nullif(btrim(note), ''))
    RETURNING id INTO made;
    PERFORM core.tell(
        ARRAY[receiver], 'delegation.' || made, coalesce(giver_name, 'Có người') || ' ủy quyền xử lý cho bạn',
        format(
            'Từ ngày %s tới hết ngày %s, bạn xử lý thay các việc đang chờ người này.',
            to_char(from_day, 'DD/MM/YYYY'), to_char(to_day, 'DD/MM/YYYY')
        ) || coalesce(E'\n' || nullif(btrim(note), ''), ''),
        format('/apps/%s/cho-xu-ly', target)
    );
    RETURN made;
END
$$;

CREATE FUNCTION core.end_delegation(delegation bigint) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    UPDATE core.delegations AS given SET ended_at = now()
    WHERE given.id = delegation AND given.app = core.app_in_use() AND given.giver = core.uid()
        AND given.row_id IS NULL AND given.ended_at IS NULL;
    RETURN FOUND;
END
$$;

GRANT EXECUTE ON FUNCTION core.app_in_use(), core.commented_row(text, bigint),
    core.comments_of(text, bigint), core.comment_on_row(text, bigint, text, text[], jsonb),
    core.drop_comment(bigint), core.my_delegations(), core.delegate(text, date, date, text),
    core.end_delegation(bigint) TO authenticated;
