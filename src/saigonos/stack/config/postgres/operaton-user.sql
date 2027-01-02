-- SPDX-License-Identifier: Apache-2.0
-- Operaton lưu mã băm SHA-512 của mật khẩu nối với salt
\getenv operaton_password CORE_OPERATON_PASSWORD
SELECT to_regclass('act_id_user') IS NOT NULL AS ready
\gset
\if :ready
UPDATE act_id_user
SET pwd_ = '{SHA-512}' || translate(
        encode(sha512(convert_to(:'operaton_password' || salt_, 'UTF8')), 'base64'), E'\n', ''
    ),
    attempts_ = 0,
    lock_exp_time_ = NULL
WHERE id_ = 'core';
\endif
