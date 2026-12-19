-- PostgreSQL 17 reference DDL for MOAI's transactional work ledger.
-- Install in an empty application database only. No EMR tables or credentials.
-- An opaque UUID refers to protected data, never a path or a native identifier.
BEGIN;
CREATE SCHEMA moai;
SET LOCAL search_path = moai, pg_catalog;

CREATE TABLE binding (
    scope_id uuid PRIMARY KEY,
    deployment_id uuid NOT NULL,
    site_id uuid NOT NULL,
    adapter_key text NOT NULL CHECK (adapter_key <> ''),
    contract_major integer NOT NULL CHECK (contract_major > 0),
    stopped boolean NOT NULL DEFAULT true,
    control_epoch bigint NOT NULL DEFAULT 0 CHECK (control_epoch >= 0),
    UNIQUE (deployment_id, site_id)
);

CREATE TABLE scan (
    scope_id uuid NOT NULL REFERENCES binding,
    source_id uuid NOT NULL,
    generation bigint NOT NULL DEFAULT 0,
    checkpoint_ref uuid,
    completed_at timestamptz,
    PRIMARY KEY (scope_id, source_id)
);

-- Submission tokens are stable across queues. Revision tokens distinguish edits.
CREATE TABLE work (
    scope_id uuid NOT NULL REFERENCES binding,
    work_id uuid NOT NULL,
    submission bytea NOT NULL CHECK (octet_length(submission) = 32),
    revision bytea NOT NULL CHECK (octet_length(revision) = 32),
    input_ref uuid NOT NULL,
    state text NOT NULL DEFAULT 'queued' CHECK (state IN
        ('queued','analyzing','previewed','review','ready','applying',
         'verify','reconcile','retry','quarantined','closed')),
    version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
    lease_owner uuid,
    lease_until timestamptz,
    lease_epoch bigint NOT NULL DEFAULT 0 CHECK (lease_epoch >= 0),
    available_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scope_id, work_id),
    UNIQUE (scope_id, submission, revision),
    UNIQUE (scope_id, work_id, submission),
    CHECK ((lease_owner IS NULL) = (lease_until IS NULL))
);
CREATE INDEX runnable ON work (scope_id, available_at, work_id)
    WHERE state IN ('queued','retry','ready','verify');

CREATE TABLE sighting (
    scope_id uuid NOT NULL,
    source_id uuid NOT NULL,
    generation bigint NOT NULL,
    work_id uuid NOT NULL,
    PRIMARY KEY (scope_id, source_id, generation, work_id),
    FOREIGN KEY (scope_id, source_id) REFERENCES scan,
    FOREIGN KEY (scope_id, work_id) REFERENCES work
);

-- Insert once for an authorized effect. Drafts and previews cannot be dispatched.
CREATE TABLE decision (
    scope_id uuid NOT NULL,
    work_id uuid NOT NULL,
    decision_id uuid NOT NULL,
    profile_revision uuid NOT NULL,
    control_epoch bigint NOT NULL CHECK (control_epoch >= 0),
    mode text NOT NULL CHECK (mode IN ('assisted','automatic')),
    principal_id uuid NOT NULL,
    reviewer_id uuid,
    qualification_id uuid,
    plan_ref uuid NOT NULL,
    plan_digest bytea NOT NULL CHECK (octet_length(plan_digest) = 32),
    issued_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    PRIMARY KEY (scope_id, decision_id),
    UNIQUE (scope_id, work_id, decision_id, mode),
    FOREIGN KEY (scope_id, work_id) REFERENCES work,
    CHECK (expires_at > issued_at),
    CHECK ((mode = 'assisted' AND reviewer_id IS NOT NULL AND qualification_id IS NULL)
        OR (mode = 'automatic' AND qualification_id IS NOT NULL AND reviewer_id IS NULL))
);

-- One row is both the write reservation and the recovery record.
CREATE TABLE operation (
    scope_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    work_id uuid NOT NULL,
    submission bytea NOT NULL,
    decision_id uuid NOT NULL,
    mode text NOT NULL,
    effect text NOT NULL CHECK (effect IN ('file','import','register','task')),
    purpose uuid NOT NULL,
    state text NOT NULL DEFAULT 'reserved' CHECK (state IN
        ('reserved','sending','verifying','uncertain','verified','no_effect')),
    receipt_ref uuid,
    changed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scope_id, operation_id),
    UNIQUE (scope_id, decision_id),
    UNIQUE (scope_id, work_id, operation_id),
    FOREIGN KEY (scope_id, work_id, submission) REFERENCES work (scope_id, work_id, submission),
    FOREIGN KEY (scope_id, work_id, decision_id, mode)
        REFERENCES decision (scope_id, work_id, decision_id, mode),
    CHECK (mode = 'assisted' OR effect = 'file'),
    CHECK (state NOT IN ('verified','no_effect') OR receipt_ref IS NOT NULL)
);
-- Exclude both new revisions and different write paths while a result is uncertain.
CREATE UNIQUE INDEX one_open_effect ON operation (scope_id, submission)
    WHERE state NOT IN ('verified','no_effect');
-- Different task purposes can follow a verified registration. Filing and import
-- are mutually exclusive for one revision, even under a new operation ID.
CREATE UNIQUE INDEX one_document ON operation (scope_id, work_id)
    WHERE effect IN ('file','import') AND state <> 'no_effect';
CREATE UNIQUE INDEX one_registration ON operation (scope_id, submission)
    WHERE effect = 'register' AND state <> 'no_effect';
CREATE UNIQUE INDEX one_task ON operation (scope_id, submission, purpose)
    WHERE effect = 'task' AND state <> 'no_effect';

CREATE TABLE office_check (
    scope_id uuid NOT NULL,
    operation_id uuid NOT NULL,
    owner_id uuid NOT NULL,
    due_at timestamptz NOT NULL,
    checked_at timestamptz,
    reviewer_id uuid,
    result text CHECK (result IN ('confirmed','correction')),
    PRIMARY KEY (scope_id, operation_id),
    FOREIGN KEY (scope_id, operation_id) REFERENCES operation,
    CHECK (num_nonnulls(checked_at, reviewer_id, result) IN (0,3))
);

CREATE TABLE audit_event (
    scope_id uuid NOT NULL REFERENCES binding,
    event_id bigint GENERATED ALWAYS AS IDENTITY,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor_id uuid NOT NULL,
    correlation_id uuid NOT NULL,
    work_id uuid,
    operation_id uuid,
    action_code text NOT NULL,
    outcome_code text NOT NULL,
    detail_ref uuid,
    PRIMARY KEY (scope_id, event_id),
    FOREIGN KEY (scope_id, work_id) REFERENCES work,
    FOREIGN KEY (scope_id, work_id, operation_id)
        REFERENCES operation (scope_id, work_id, operation_id),
    CHECK (operation_id IS NULL OR work_id IS NOT NULL)
);

-- Use a separate runtime role without ownership, superuser or BYPASSRLS.
-- The trusted server sets this value locally in each transaction only after
-- checking the user or worker assignment. Never let clients submit SQL.
-- A missing setting and a reset pooled connection both select no rows.
CREATE FUNCTION moai.active_scope() RETURNS uuid
    LANGUAGE sql STABLE SECURITY INVOKER
    AS $$ SELECT nullif(current_setting('moai.scope_id', true), '')::uuid $$;

DO $policies$
DECLARE
    relation_name text;
BEGIN
    FOREACH relation_name IN ARRAY ARRAY[
        'binding','scan','work','sighting','decision','operation','office_check','audit_event'
    ] LOOP
        EXECUTE format('ALTER TABLE moai.%I ENABLE ROW LEVEL SECURITY', relation_name);
        EXECUTE format('ALTER TABLE moai.%I FORCE ROW LEVEL SECURITY', relation_name);
        EXECUTE format(
            'CREATE POLICY authorized_scope ON moai.%I
             USING (scope_id = moai.active_scope())
             WITH CHECK (scope_id = moai.active_scope())', relation_name
        );
    END LOOP;
END
$policies$;
COMMIT;
