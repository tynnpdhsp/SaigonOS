-- SPDX-License-Identifier: Apache-2.0
CREATE OR REPLACE FUNCTION cap_nhat_nguoi_dung() RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    nguoi text := core.uid();
    thong_tin jsonb := core.claims();
BEGIN
    IF nguoi IS NULL THEN
        RAISE EXCEPTION 'Cần đăng nhập để ghi thông tin người dùng'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    INSERT INTO phong_may.nguoi_dung AS cu (ma, ho_ten, vai)
    VALUES (
        nguoi,
        coalesce(
            nullif(concat_ws(
                ' ',
                nullif(btrim(thong_tin ->> 'family_name'), ''),
                nullif(btrim(thong_tin ->> 'given_name'), '')
            ), ''),
            nullif(btrim(thong_tin ->> 'name'), ''),
            thong_tin ->> 'preferred_username',
            nguoi
        ),
        ARRAY(
            SELECT vai
            FROM jsonb_array_elements_text(thong_tin -> 'realm_access' -> 'roles') AS vai
            WHERE vai LIKE 'phong-may.%'
            ORDER BY vai
        )
    )
    ON CONFLICT (ma) DO UPDATE
    SET ho_ten = excluded.ho_ten, vai = excluded.vai, cap_nhat_luc = now()
    WHERE (cu.ho_ten, cu.vai) IS DISTINCT FROM (excluded.ho_ten, excluded.vai);
END
$$;
