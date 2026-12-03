-- Nawat prototype schema (architecture document, Section H.2). Safe to run on every start.

CREATE TABLE IF NOT EXISTS app_user (
  user_id       serial PRIMARY KEY,
  email         text UNIQUE NOT NULL,
  display_name  text NOT NULL,
  role          text NOT NULL CHECK (role IN ('analyst', 'reviewer', 'admin')),
  password_hash text NOT NULL
);

CREATE TABLE IF NOT EXISTS session (
  token      text PRIMARY KEY,
  user_id    int  NOT NULL REFERENCES app_user,
  expires_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS initiative (
  initiative_id serial PRIMARY KEY,
  title         text NOT NULL,
  created_by    int  NOT NULL REFERENCES app_user,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- confirmed requirements; a version never changes after it is written
CREATE TABLE IF NOT EXISTS initiative_version (
  iv_id         serial PRIMARY KEY,
  initiative_id int  NOT NULL REFERENCES initiative,
  version       int  NOT NULL,
  sector        text NOT NULL DEFAULT '',
  description   text NOT NULL,
  requirements  jsonb NOT NULL,          -- [{id, text, mandatory}]
  example_id    text,                    -- set when loaded from an example brief
  content_hash  text NOT NULL,
  created_by    int  NOT NULL REFERENCES app_user,
  created_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (initiative_id, version)
);

CREATE TABLE IF NOT EXISTS release (
  release_id   text PRIMARY KEY,
  manifest     jsonb NOT NULL,
  status       text NOT NULL CHECK (status IN ('candidate', 'active', 'retired')),
  activated_at timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_release ON release ((true)) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS assessment (
  assessment_id      serial PRIMARY KEY,
  iv_id              int  NOT NULL REFERENCES initiative_version,
  candidate_set_hash text NOT NULL,
  snapshot_id        text NOT NULL,
  release_id         text NOT NULL REFERENCES release,
  backend            text NOT NULL,      -- replay | mac | gpu, as configured when the job was created
  status             text NOT NULL DEFAULT 'queued' CHECK (status IN
                       ('queued', 'running', 'draft', 'submitted', 'approved', 'rejected', 'superseded', 'cancelled', 'failed')),
  lease_owner        text,
  lease_until        timestamptz,
  attempts           int  NOT NULL DEFAULT 0,
  rows_total         int  NOT NULL,
  content_hash       text,
  created_by         int  NOT NULL REFERENCES app_user,
  created_at         timestamptz NOT NULL DEFAULT now(),
  started_at         timestamptz,
  finished_at        timestamptz,
  UNIQUE (iv_id, candidate_set_hash, snapshot_id, release_id)
);
CREATE INDEX IF NOT EXISTS assessment_claim ON assessment (created_at) WHERE status IN ('queued', 'running');

CREATE TABLE IF NOT EXISTS assessment_candidate (
  assessment_id    int  REFERENCES assessment,
  profile_id       text,
  rank             int  NOT NULL,
  added_by_analyst bool NOT NULL,
  PRIMARY KEY (assessment_id, profile_id)
);

-- the rows a job must produce, written in the same transaction as the job
CREATE TABLE IF NOT EXISTS row_plan (
  assessment_id int  REFERENCES assessment,
  row_key       text,
  payload       jsonb NOT NULL,          -- requirement, component, quotes shown to the model
  PRIMARY KEY (assessment_id, row_key)
);

-- written only by the lease holder; the key stops a row being saved twice
CREATE TABLE IF NOT EXISTS row_result (
  assessment_id     int  REFERENCES assessment,
  row_key           text,
  status            text NOT NULL CHECK (status IN ('ok', 'failed')),
  label             text CHECK (label IN ('reusable', 'adaptable', 'conflict', 'unknown', 'no_bearing')),
  evidence_quote_id text,
  failure           text,
  p_yes             real,
  reasoning         text,
  endpoint          text,               -- server that answered; empty when none did
  tokens_out        int,
  latency_ms        int,
  worker            text NOT NULL,
  saved_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (assessment_id, row_key)
);
CREATE INDEX IF NOT EXISTS row_result_status ON row_result (assessment_id, status);

-- analyst corrections; the latest one per row is the label in the draft
CREATE TABLE IF NOT EXISTS label_change (
  change_id     serial PRIMARY KEY,
  assessment_id int  NOT NULL,
  row_key       text NOT NULL,
  label         text NOT NULL CHECK (label IN ('reusable', 'adaptable', 'conflict', 'unknown', 'no_bearing')),
  reason        text NOT NULL,
  changed_by    int  NOT NULL REFERENCES app_user,
  changed_at    timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (assessment_id, row_key) REFERENCES row_result
);

CREATE TABLE IF NOT EXISTS review (
  review_id     serial PRIMARY KEY,
  assessment_id int  NOT NULL REFERENCES assessment,
  reviewer_id   int  NOT NULL REFERENCES app_user,
  decision      text NOT NULL CHECK (decision IN ('approved', 'rejected')),
  content_hash  text NOT NULL,
  reason        text,
  decided_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_log (
  audit_id serial PRIMARY KEY,
  at       timestamptz NOT NULL DEFAULT now(),
  actor    text NOT NULL,
  action   text NOT NULL,
  object   text NOT NULL,
  detail   jsonb
);
CREATE INDEX IF NOT EXISTS audit_object ON audit_log (object);

-- stage timings (feedback point 5: the 90-second target measured end to end, by stage)
ALTER TABLE assessment ADD COLUMN IF NOT EXISTS build_ms      int;          -- retrieval + row building, in the API
ALTER TABLE assessment ADD COLUMN IF NOT EXISTS claimed_at    timestamptz;  -- last claim by a worker
ALTER TABLE assessment ADD COLUMN IF NOT EXISTS step1_done_at timestamptz;
ALTER TABLE assessment ADD COLUMN IF NOT EXISTS step2_done_at timestamptz;
ALTER TABLE assessment ADD COLUMN IF NOT EXISTS servers       text;         -- servers tried for this attempt, in order
ALTER TABLE row_result ADD COLUMN IF NOT EXISTS step1_ms      int;
ALTER TABLE row_result ADD COLUMN IF NOT EXISTS step2_ms      int;
ALTER TABLE row_result ADD COLUMN IF NOT EXISTS step1_server  text;
ALTER TABLE row_result ALTER COLUMN endpoint DROP NOT NULL;

-- An analyst's correction of the answer for a whole requirement (Reuse / Adapt / Conflict / Unclear / Gap).
-- The latest one per requirement counts; all are kept for the audit trail and in the content hash.
CREATE TABLE IF NOT EXISTS verdict_change (
  change_id      serial PRIMARY KEY,
  assessment_id  int  NOT NULL REFERENCES assessment,
  requirement_id text NOT NULL,
  verdict        text NOT NULL CHECK (verdict IN ('reuse', 'adapt', 'conflict', 'unclear', 'gap')),
  reason         text NOT NULL,
  changed_by     int  NOT NULL REFERENCES app_user,
  changed_at     timestamptz NOT NULL DEFAULT now()
);

-- monitoring (metrics.py): retrieval drift signal, and worker liveness
ALTER TABLE assessment ADD COLUMN IF NOT EXISTS bm25_top_score real;        -- BM25 score of the best-matching system
CREATE TABLE IF NOT EXISTS worker_heartbeat (
  worker_id text PRIMARY KEY,
  seen_at   timestamptz NOT NULL DEFAULT now()
);

-- reliability: a job that keeps failing stops after NAWAT_MAX_ATTEMPTS tries (status 'failed', reason kept)
ALTER TABLE assessment ADD COLUMN IF NOT EXISTS failure text;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'assessment_status_check'
                 AND pg_get_constraintdef(oid) LIKE '%failed%') THEN
    ALTER TABLE assessment DROP CONSTRAINT IF EXISTS assessment_status_check;
    ALTER TABLE assessment ADD CONSTRAINT assessment_status_check CHECK (status IN
      ('queued', 'running', 'draft', 'submitted', 'approved', 'rejected', 'superseded', 'cancelled', 'failed'));
  END IF;
END $$;

-- backups (backup/backup.sh records each one; monitoring alerts when the newest is too old)
CREATE TABLE IF NOT EXISTS backup_log (
  backup_id serial PRIMARY KEY,
  file      text NOT NULL,
  bytes     bigint NOT NULL,
  seconds   int NOT NULL,
  taken_at  timestamptz NOT NULL DEFAULT now()
);

-- sign-in rate limit (routes/auth.py): failed attempts in the last 15 minutes, per email and per address
CREATE TABLE IF NOT EXISTS login_failure (
  email text NOT NULL,
  ip    text NOT NULL,
  at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS login_failure_email ON login_failure (email, at);
CREATE INDEX IF NOT EXISTS login_failure_ip ON login_failure (ip, at);

-- FR7: a replay re-runs a finished assessment's stored rows with its recorded release (routes/replay.py)
ALTER TABLE assessment ADD COLUMN IF NOT EXISTS replay_of int REFERENCES assessment (assessment_id);

-- Least privilege (proposal Section 9; Initial Implementation feedback points 1 and 2, see nawat/access.py).
-- coverage: the companies a user works for; NULL = the whole portfolio (the central holdco team).
-- initiative.company: the company planning the initiative; NULL = a group-level initiative.
ALTER TABLE app_user   ADD COLUMN IF NOT EXISTS coverage text[];
ALTER TABLE initiative ADD COLUMN IF NOT EXISTS company  text;
