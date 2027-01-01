-- SPDX-License-Identifier: Apache-2.0
\getenv postgres_password POSTGRES_PASSWORD
\getenv keycloak_password KEYCLOAK_DB_PASSWORD
\getenv postgrest_password POSTGREST_DB_PASSWORD
\getenv core_password CORE_DB_PASSWORD
\getenv operaton_password OPERATON_DB_PASSWORD
\getenv centrifugo_password CENTRIFUGO_DB_PASSWORD
SELECT format('ALTER ROLE %I PASSWORD %L', wanted.role, wanted.password)
FROM (
    VALUES ('postgres', :'postgres_password'),
        ('keycloak', :'keycloak_password'),
        ('authenticator', :'postgrest_password'),
        ('core_service', :'core_password'),
        ('operaton', :'operaton_password'),
        ('centrifugo', :'centrifugo_password')
) AS wanted (role, password)
JOIN pg_roles ON pg_roles.rolname = wanted.role
\gexec
