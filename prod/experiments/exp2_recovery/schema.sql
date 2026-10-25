DROP TABLE IF EXISTS assessment, row_plan, row_result, row_result_naive, model_call, job_event CASCADE;

CREATE TABLE assessment (
  assessment_id text PRIMARY KEY,
  status        text NOT NULL DEFAULT 'queued',   -- queued | running | done
  lease_owner   text,
  lease_until   timestamptz,
  attempts      int  NOT NULL DEFAULT 0,
  content_hash  text,
  created_at    timestamptz NOT NULL DEFAULT clock_timestamp(),
  finished_at   timestamptz
);
CREATE INDEX assessment_claim ON assessment (created_at) WHERE status IN ('queued', 'running');

-- the rows an assessment must produce, written together with the job
CREATE TABLE row_plan (
  assessment_id text REFERENCES assessment,
  row_key       text,
  PRIMARY KEY (assessment_id, row_key)
);

-- production design: one row per (assessment, row), written only by the lease holder
CREATE TABLE row_result (
  assessment_id text REFERENCES assessment,
  row_key       text,
  label         text NOT NULL,
  worker        text NOT NULL,
  saved_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (assessment_id, row_key)
);

-- control design: no key, no lease check
CREATE TABLE row_result_naive (
  assessment_id text,
  row_key       text,
  label         text,
  worker        text,
  saved_at      timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- bookkeeping for the measurements only
CREATE TABLE model_call (assessment_id text, row_key text, worker text, at timestamptz DEFAULT clock_timestamp());
CREATE TABLE job_event  (assessment_id text, worker text, event text, at timestamptz DEFAULT clock_timestamp());
