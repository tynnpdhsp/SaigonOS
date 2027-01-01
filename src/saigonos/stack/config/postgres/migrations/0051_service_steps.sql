-- SPDX-License-Identifier: Apache-2.0
-- Việc tự động gọi service bên ngoài: step là việc gọi service đang chờ hoặc vừa có kết quả, 0 là chạy từ đầu
ALTER TABLE core.automation_runs
    ADD COLUMN step integer NOT NULL DEFAULT 0,
    DROP CONSTRAINT automation_runs_status_check,
    ADD CONSTRAINT automation_runs_status_check
        CHECK (status IN ('waiting', 'calling', 'done', 'failed', 'stopped'));

-- given là giá trị của các trường được gửi đi, answer là các giá trị lấy từ nội dung trả về. Dòng bị xóa khi chạy xong
CREATE TABLE core.automation_calls (
    run_id bigint NOT NULL REFERENCES core.automation_runs (id) ON DELETE CASCADE,
    step integer NOT NULL CHECK (step > 0),
    given jsonb NOT NULL,
    answer jsonb,
    sending boolean NOT NULL DEFAULT false,
    failures integer NOT NULL DEFAULT 0,
    next_attempt_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, step)
);
ALTER TABLE core.automation_calls ENABLE ROW LEVEL SECURITY;
CREATE POLICY core_service_all ON core.automation_calls TO core_service USING (true) WITH CHECK (true);
GRANT SELECT, UPDATE, DELETE ON core.automation_calls TO core_service;

CREATE FUNCTION core.ask_service(run bigint, place integer, given jsonb) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    UPDATE core.automation_runs AS runs SET step = place
    WHERE runs.id = run AND runs.app = core.calling_app();
    IF NOT FOUND THEN
        RETURN;
    END IF;
    INSERT INTO core.automation_calls AS calls (run_id, step, given) VALUES (run, place, given)
    ON CONFLICT ON CONSTRAINT automation_calls_pkey DO UPDATE
        SET given = excluded.given, answer = NULL, sending = false, failures = 0, next_attempt_at = now();
    PERFORM pg_notify('automation_calls', '');
END
$$;

CREATE OR REPLACE FUNCTION core.perform_run(run bigint) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    job core.automation_runs;
    before text := current_setting('saigonos.chain', true);
    given jsonb;
    asked integer;
    problem text;
    sort text;
BEGIN
    SELECT * INTO job FROM core.automation_runs AS runs
    WHERE runs.id = run AND runs.app = core.calling_app() FOR UPDATE;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    BEGIN
        PERFORM set_config('saigonos.chain', (job.depth + 1)::text, true);
        IF job.step = 0 THEN
            EXECUTE format(
                'SELECT %I.%I($1, $2)', replace(job.app, '-', '_'),
                format('run_%s_%s', job.table_name, job.automation)
            ) USING job.row_id, run;
        ELSE
            SELECT calls.answer INTO given FROM core.automation_calls AS calls
            WHERE calls.run_id = run AND calls.step = job.step;
            EXECUTE format(
                'SELECT %I.%I($1, $2, $3)', replace(job.app, '-', '_'),
                format('run%s_%s_%s', job.step, job.table_name, job.automation)
            ) USING job.row_id, run, coalesce(given, '{}');
        END IF;
    EXCEPTION WHEN OTHERS THEN
        problem := left(SQLERRM, 1000);
        sort := SQLSTATE;
    END;
    PERFORM set_config('saigonos.chain', coalesce(before, ''), true);
    SELECT runs.step INTO asked FROM core.automation_runs AS runs WHERE runs.id = run;
    UPDATE core.automation_runs AS runs
    SET status = CASE WHEN problem IS NOT NULL THEN 'failed' WHEN asked <> job.step THEN 'calling' ELSE 'done' END,
        error = problem, code = sort, attempts = runs.attempts + 1,
        finished_at = CASE WHEN problem IS NULL AND asked <> job.step THEN NULL ELSE clock_timestamp() END
    WHERE runs.id = run;
    IF problem IS NULL AND asked = job.step THEN
        DELETE FROM core.automation_calls AS calls WHERE calls.run_id = run;
    END IF;
    RETURN problem;
END
$$;

GRANT EXECUTE ON FUNCTION core.ask_service(bigint, integer, jsonb) TO authenticated;
