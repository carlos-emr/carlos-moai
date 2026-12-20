-- SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
-- SPDX-License-Identifier: AGPL-3.0-only
-- SQLite reference schema for one MOAI deployment and site on local disk.
-- Bootstrap an empty file only. Validate its binding before opening it for work.
-- On every connection enable foreign keys, recursive triggers, FULL sync and
-- a bounded busy timeout before starting a transaction. Verify WAL is active.
-- UUIDs are 16 bytes in standard network order. Instants are UTC epoch milliseconds.
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = ON;
PRAGMA synchronous = FULL;
PRAGMA busy_timeout = 5000;

BEGIN IMMEDIATE;

CREATE TABLE binding (
    scope_id BLOB NOT NULL PRIMARY KEY CHECK (length(scope_id) = 16),
    deployment_id BLOB NOT NULL CHECK (length(deployment_id) = 16),
    site_id BLOB NOT NULL CHECK (length(site_id) = 16),
    adapter_key TEXT NOT NULL CHECK (adapter_key <> ''),
    contract_major INTEGER NOT NULL CHECK (contract_major > 0),
    stopped INTEGER NOT NULL DEFAULT 1 CHECK (stopped IN (0,1)),
    control_epoch INTEGER NOT NULL DEFAULT 0 CHECK (control_epoch >= 0),
    UNIQUE (deployment_id, site_id)
) STRICT;

-- A file is permanently assigned to one binding. Control state remains mutable.
CREATE UNIQUE INDEX one_binding ON binding ((1));
CREATE TRIGGER fixed_binding BEFORE UPDATE OF
    scope_id, deployment_id, site_id, adapter_key, contract_major ON binding
BEGIN
    SELECT RAISE(ABORT, 'immutable binding');
END;
CREATE TRIGGER retain_binding BEFORE DELETE ON binding
BEGIN
    SELECT RAISE(ABORT, 'immutable binding');
END;

CREATE TABLE scan (
    scope_id BLOB NOT NULL REFERENCES binding (scope_id),
    source_id BLOB NOT NULL CHECK (length(source_id) = 16),
    generation INTEGER NOT NULL DEFAULT 0 CHECK (generation >= 0),
    checkpoint_ref BLOB CHECK (length(checkpoint_ref) = 16),
    completed_at INTEGER,
    PRIMARY KEY (scope_id, source_id)
) STRICT;

-- Submission tokens are stable across queues. Revision tokens distinguish edits.
CREATE TABLE work (
    scope_id BLOB NOT NULL REFERENCES binding (scope_id),
    work_id BLOB NOT NULL CHECK (length(work_id) = 16),
    submission BLOB NOT NULL CHECK (length(submission) = 32),
    revision BLOB NOT NULL CHECK (length(revision) = 32),
    input_ref BLOB NOT NULL CHECK (length(input_ref) = 16),
    state TEXT NOT NULL DEFAULT 'queued' CHECK (state IN
        ('queued','analyzing','previewed','review','ready','applying',
         'verify','reconcile','retry','quarantined','closed')),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    lease_owner BLOB CHECK (length(lease_owner) = 16),
    lease_until INTEGER,
    lease_epoch INTEGER NOT NULL DEFAULT 0 CHECK (lease_epoch >= 0),
    available_at INTEGER NOT NULL DEFAULT (CAST(round(unixepoch('subsec') * 1000) AS INTEGER)),
    PRIMARY KEY (scope_id, work_id),
    UNIQUE (scope_id, submission, revision),
    UNIQUE (scope_id, work_id, submission),
    CHECK ((lease_owner IS NULL) = (lease_until IS NULL))
) STRICT;
CREATE INDEX runnable ON work (scope_id, available_at, work_id)
    WHERE state IN ('queued','retry','ready','verify');

CREATE TABLE sighting (
    scope_id BLOB NOT NULL CHECK (length(scope_id) = 16),
    source_id BLOB NOT NULL CHECK (length(source_id) = 16),
    generation INTEGER NOT NULL CHECK (generation >= 0),
    work_id BLOB NOT NULL CHECK (length(work_id) = 16),
    PRIMARY KEY (scope_id, source_id, generation, work_id),
    FOREIGN KEY (scope_id, source_id) REFERENCES scan (scope_id, source_id),
    FOREIGN KEY (scope_id, work_id) REFERENCES work (scope_id, work_id)
) STRICT;

-- Insert once for an authorized effect. Drafts and previews cannot be dispatched.
CREATE TABLE decision (
    scope_id BLOB NOT NULL CHECK (length(scope_id) = 16),
    work_id BLOB NOT NULL CHECK (length(work_id) = 16),
    decision_id BLOB NOT NULL CHECK (length(decision_id) = 16),
    profile_revision BLOB NOT NULL CHECK (length(profile_revision) = 16),
    step_key TEXT NOT NULL CHECK (length(step_key) > 0),
    effect TEXT NOT NULL CHECK (effect IN ('file','import','register','task')),
    purpose BLOB NOT NULL CHECK (length(purpose) = 16),
    control_epoch INTEGER NOT NULL CHECK (control_epoch >= 0),
    mode TEXT NOT NULL CHECK (mode IN ('assisted','automatic')),
    principal_id BLOB NOT NULL CHECK (length(principal_id) = 16),
    reviewer_id BLOB CHECK (length(reviewer_id) = 16),
    activation_id BLOB CHECK (length(activation_id) = 16),
    plan_ref BLOB NOT NULL CHECK (length(plan_ref) = 16),
    plan_digest BLOB NOT NULL CHECK (length(plan_digest) = 32),
    issued_at INTEGER NOT NULL DEFAULT (CAST(round(unixepoch('subsec') * 1000) AS INTEGER)),
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (scope_id, decision_id),
    UNIQUE (scope_id, work_id, decision_id, mode, effect, purpose),
    FOREIGN KEY (scope_id, work_id) REFERENCES work (scope_id, work_id),
    CHECK (mode = 'assisted' OR effect = 'file'),
    CHECK (expires_at > issued_at),
    CHECK ((mode = 'assisted' AND reviewer_id IS NOT NULL AND activation_id IS NULL)
        OR (mode = 'automatic' AND activation_id IS NOT NULL AND reviewer_id IS NULL))
) STRICT;

-- One row is both the write reservation and the recovery record.
CREATE TABLE operation (
    scope_id BLOB NOT NULL CHECK (length(scope_id) = 16),
    operation_id BLOB NOT NULL CHECK (length(operation_id) = 16),
    work_id BLOB NOT NULL CHECK (length(work_id) = 16),
    submission BLOB NOT NULL,
    decision_id BLOB NOT NULL CHECK (length(decision_id) = 16),
    mode TEXT NOT NULL,
    effect TEXT NOT NULL CHECK (effect IN ('file','import','register','task')),
    purpose BLOB NOT NULL CHECK (length(purpose) = 16),
    state TEXT NOT NULL DEFAULT 'reserved' CHECK (state IN
        ('reserved','sending','verifying','uncertain','verified','no_effect')),
    receipt_ref BLOB CHECK (length(receipt_ref) = 16),
    changed_at INTEGER NOT NULL DEFAULT (CAST(round(unixepoch('subsec') * 1000) AS INTEGER)),
    PRIMARY KEY (scope_id, operation_id),
    UNIQUE (scope_id, decision_id),
    UNIQUE (scope_id, work_id, operation_id),
    FOREIGN KEY (scope_id, work_id, submission) REFERENCES work (scope_id, work_id, submission),
    FOREIGN KEY (scope_id, work_id, decision_id, mode, effect, purpose)
        REFERENCES decision (scope_id, work_id, decision_id, mode, effect, purpose),
    CHECK (mode = 'assisted' OR effect = 'file'),
    CHECK (state NOT IN ('verified','no_effect') OR receipt_ref IS NOT NULL)
) STRICT;
-- Exclude both new revisions and different write paths while a result is uncertain.
CREATE UNIQUE INDEX one_open_effect ON operation (scope_id, submission)
    WHERE state NOT IN ('verified','no_effect');
-- A filing or import consumes the submission across all revisions and queues.
-- Only proven no_effect releases this slot. Follow-ups have their own identity.
CREATE UNIQUE INDEX one_document ON operation (scope_id, submission)
    WHERE effect IN ('file','import') AND state <> 'no_effect';
CREATE UNIQUE INDEX one_registration ON operation (scope_id, submission)
    WHERE effect = 'register' AND state <> 'no_effect';
-- The same business purpose keeps its token across assignees and revisions.
-- The approved plan binds the recipient. Reassignment never inserts another task.
CREATE UNIQUE INDEX one_task ON operation (scope_id, submission, purpose)
    WHERE effect = 'task' AND state <> 'no_effect';

CREATE TABLE office_check (
    scope_id BLOB NOT NULL CHECK (length(scope_id) = 16),
    operation_id BLOB NOT NULL CHECK (length(operation_id) = 16),
    owner_id BLOB NOT NULL CHECK (length(owner_id) = 16),
    due_at INTEGER NOT NULL,
    checked_at INTEGER,
    reviewer_id BLOB CHECK (length(reviewer_id) = 16),
    result TEXT CHECK (result IN ('confirmed','correction')),
    PRIMARY KEY (scope_id, operation_id),
    FOREIGN KEY (scope_id, operation_id) REFERENCES operation (scope_id, operation_id),
    CHECK ((checked_at IS NULL AND reviewer_id IS NULL AND result IS NULL)
        OR (checked_at IS NOT NULL AND reviewer_id IS NOT NULL AND result IS NOT NULL))
) STRICT;

CREATE TABLE audit_event (
    scope_id BLOB NOT NULL REFERENCES binding (scope_id),
    event_id INTEGER PRIMARY KEY,
    recorded_at INTEGER NOT NULL DEFAULT (CAST(round(unixepoch('subsec') * 1000) AS INTEGER)),
    actor_id BLOB NOT NULL CHECK (length(actor_id) = 16),
    correlation_id BLOB NOT NULL CHECK (length(correlation_id) = 16),
    work_id BLOB CHECK (length(work_id) = 16),
    operation_id BLOB CHECK (length(operation_id) = 16),
    action_code TEXT NOT NULL,
    outcome_code TEXT NOT NULL,
    detail_ref BLOB CHECK (length(detail_ref) = 16),
    FOREIGN KEY (scope_id, work_id) REFERENCES work (scope_id, work_id),
    FOREIGN KEY (scope_id, work_id, operation_id)
        REFERENCES operation (scope_id, work_id, operation_id),
    CHECK (operation_id IS NULL OR work_id IS NOT NULL)
) STRICT;

-- Guard against accidental mutation by the application. File access is
-- controlled by the host. The separate audit export survives a file restore.
CREATE TRIGGER decision_no_update BEFORE UPDATE ON decision
BEGIN
    SELECT RAISE(ABORT, 'immutable decision');
END;
CREATE TRIGGER decision_no_delete BEFORE DELETE ON decision
BEGIN
    SELECT RAISE(ABORT, 'immutable decision');
END;
CREATE TRIGGER fixed_operation BEFORE UPDATE OF
    scope_id, operation_id, work_id, submission, decision_id, mode, effect, purpose ON operation
BEGIN
    SELECT RAISE(ABORT, 'immutable operation key and intent');
END;
CREATE TRIGGER terminal_operation BEFORE UPDATE ON operation
WHEN OLD.state IN ('verified','no_effect')
BEGIN
    SELECT RAISE(ABORT, 'terminal operation');
END;
CREATE TRIGGER retain_operation BEFORE DELETE ON operation
BEGIN
    SELECT RAISE(ABORT, 'retain operation');
END;
CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_event
BEGIN
    SELECT RAISE(ABORT, 'append-only audit');
END;
CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_event
BEGIN
    SELECT RAISE(ABORT, 'append-only audit');
END;

PRAGMA user_version = 3;
COMMIT;
