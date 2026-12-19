<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Storage contract

[Architecture](technical-architecture.md) · [SQLite schema](../contracts/ledger.sql) · [Operations](operations.md) · [Acceptance](acceptance.md)

**Default installation.** Run the application on one host with embedded SQLite. Give each binding (one EMR deployment and site) its own file on encrypted, persistent local storage. Multiple browsers can review work and several workers can process documents concurrently. SQLite serializes the short writes to each file. A clinic can run preview, assisted operation and authorized unattended filing with this configuration.

## 1. Selecting a provider

| Deployment setting | Default and meaning |
| --- | --- |
| `storage.provider` | `sqlite` when omitted. The first release needs only the SQLite driver. Reject an unknown or unavailable explicit selection. |
| `storage.directory` | The private `ledger` directory under the configured application data root. The service derives a subdirectory from the binding UUID and uses `ledger.sqlite` within it. |
| `storage.sqlite.busyTimeoutMs` | `5000` per connection, capped by the remaining operation deadline. |

Resolve the provider from the installed registry at startup. The deployment owns these settings. A document, browser request or workflow rule cannot select a driver, path or connection string. A missing commissioned store must stop the binding. Never silently create a replacement file, switch providers or use an in-memory database on failure.

The storage provider and [EMR adapter](emr-adapters.md) are independent. MOAI uses its own ledger for durable work and recovery. The EMR owns the clinical transaction. An intake database is a separate read-only input. Swapping the ledger cannot change EMR requests, identity checks or the contents of a filing plan.

## 2. Interface shared by providers

The application depends on a `LedgerStore` interface. Pass an authenticated scope, actor, correlation ID and deadline to each call. Return domain records and typed outcomes. Keep SQL, driver handles, lock strategy, versioned migrations and exception mapping inside the provider. The provider exposes atomic operations so callers cannot commit half of a transition.

| Operation | Atomic guarantee |
| --- | --- |
| `open` / `read` | Validate the expected binding, schema version and caller access. Read one scope at a time, including counts and audit exports. |
| `recordPage` | Compare generation and cursor. Record unique submissions and sightings and advance the checkpoint together. |
| `recordEventPage` | Check stream, expected cursor, positions and cumulative admissions. Commit events, protected proof references, coverage and the next cursor together. Keep this checkpoint separate from discovery. |
| `recordStep` | Version each [task](modules.md) and its prerequisites. Schedule once per work item, workflow revision and step. Reuse an existing follow-up for the same binding, submission and purpose across steps and revisions. Repeat that check atomically at reservation. |
| `claimNext` / `renew` | Grant one live lease per item. Return owner, epoch, version and expiry. A stale owner cannot renew or publish results. |
| `recordDecision` / `applyCommand` | Check expected version and authority. Commit the decision or control change, audit and command result together. Reuse the saved result for an authorized identical replay. |
| `recordShadowCase` | Enroll each submission once per run and freeze the first prediction and its evidence before adding outcomes. No executable decision, operation or daily slot. |
| `recordObservation` / `reviewShadowCase` | Deduplicate source observations. Append evidence, optional labels and review revisions with actor, time and audit. New material evidence reopens the affected review and flags stale summaries. |
| `snapshotEvaluation` | Optionally record the cohort, evidence available, outstanding work and policy revision as of a chosen boundary. Reject stale writes. Preserve incomplete snapshots with their gaps. |
| `reserve` | Enforce one filing or import per binding and original submission across all revisions. Check pending effects and prior receipts, reserve the operation key and any daily capacity, advance work and append audit together. |
| `beginDispatch` | Recheck current controls, decision, lease, version and deadline. Exactly one caller can commit the transition from `reserved` to `sending`. |
| `recordOutcome` | Persist evidence of the effect or uncertainty. For verified filings commit the receipt, work disposition, office check and audit together. |
| `listUnresolved` / `snapshot` | Recover the same pending operation IDs after restart. Produce a consistent backup with scope, schema version, snapshot time and last audit event. |

Use the same interface for local profile revisions, approval evidence, supervisor activations and command receipts. Return `applied`, `replay`, `stale`, `conflict`, `denied`, `busy`, `unavailable` or `unknownCommit` for mutations. Only a new `applied` result from `beginDispatch` permits the remote call. On an ambiguous local commit, reread the durable state under the original key. Treat an observed `sending` as potentially sent and reconcile. A database retry must never repeat an EMR call.

For shadow mode, key each run by scope and run UUID, each case by run and stable submission token, each prediction by case and step, and each observation by case and source event key or canonical evidence digest. Ignore a poll timestamp alone when identifying repeat observations. Store protected fields under encrypted references. Keep comparison results and review revisions append-only. For automatic decisions `activation_id` references an explicit supervisor authorization of the current scope. That record may reference available evidence. It never requires a shadow report. Include step, journal and shadow records in retention, backups and provider migrations. These records extend the core [ledger schema](../contracts/ledger.sql) through provider migrations.

## 3. SQLite provider

**Initialize.** Use a maintained, patched SQLite build supporting strict tables, partial indexes, `RETURNING` and subsecond Unix timestamps. Commission a new file explicitly using the [reference DDL](../contracts/ledger.sql), insert its expected binding with dispatch stopped and validate it before activation. Check the embedded library's actual feature support and schema version. Use ordered provider migrations with a verified backup and exclusive maintenance access. Refuse a newer unsupported schema.

**Document identity.** Schema version 3 keys `one_document` by `(scope_id, submission)`. Both `file` and `import` occupy the same slot through verification, even if the work ID, revision, queue, decision or mode changes. Only a recorded `no_effect` with proof frees the slot for a fresh decision. A later revision of a verified submission goes to staff for investigation. Follow-ups can still use the original receipt.

**Upgrade from version 2.** With dispatch stopped, rebuild `one_document` using the version 3 definition and set `user_version` to 3 in the same transaction. If several qualifying operations share a submission, roll back the entire migration and require reconciliation. Preserve all operation keys and receipts. Never discard a record to make the index fit.

**Step authorization.** The `decision` row pins the step key, effect and purpose under the immutable profile revision. Bind prerequisite receipts, exact module versions, accepted fields, settings and the decision deadline in the protected plan digest. The reservation must match the approved mode, effect and purpose. The host checks prerequisite status and recomputes the plan digest before sending. Preserve earlier recovery references and verify prior effects before replacing a decision.

**Follow-up identity.** Map each approved business purpose to a stable opaque 16-byte token per binding. Include the assignee in the approved plan and its digest. Exclude the assignee from the purpose token. The `one_task` index permits a replacement create only after proven `no_effect`. Preserve the original submission key when reopening a filed document. Reconcile uncertain links or earlier recipient-based keys before allowing any new create.

**Isolate.** Authorize the scope before selecting a file. Open an existing file in read/write mode without the create flag. Check the stored scope, deployment, site, adapter key and contract major against trusted configuration. Never share a connection across bindings or attach another clinic's database. Scope all queries and use composite foreign keys. SQLite has no per-user database roles. Restrict the file, directory, temporary storage, backups and journal files to the service and authorized maintenance processes. Use separate service identities and volumes where clinics require independent host access.

**Configure.** Enable write-ahead logging (`journal_mode=WAL`) at initialization. Before starting a transaction on every connection verify WAL, enable `foreign_keys` and `recursive_triggers`, set `synchronous=FULL` and apply the busy timeout. Use the same local filesystem for the database, `-wal` and `-shm` files. Exclude network shares, synchronized folders and ephemeral container layers. Store UUIDs as 16 bytes in network order, opaque digests as 32 bytes and instants as UTC epoch milliseconds. Expose the same typed IDs and instants through every provider.

**Claim and commit.** Use `BEGIN IMMEDIATE` for read-modify-write operations. Once admitted, sample the clock, choose the next eligible row in stable order, and condition the update on its expected state, version and absent or expired lease. Increment both epoch and version on acquisition. Consume the returned row, append the audit event and commit before handing out the lease. A zero-row update means no claim. Recheck ownership and expiry on every later change. Complete or roll back quickly. Render, infer, fetch bytes and call the EMR outside the transaction.

**Handle contention.** A busy writer can wait within the configured budget. After a proven rollback, requeue with bounded backoff and reevaluate the entire local operation. On an uncertain commit use `unknownCommit`. Disk exhaustion, corrupt data, an inaccessible volume or failed durability checks suspend dispatch and alert the operator. Monitor writer wait, free space, WAL growth, checkpoint progress and backup age. Close read transactions promptly so checkpoints can progress.

**Back up and restore.** Use the SQLite online backup API to capture a consistent snapshot including committed changes still in the WAL. Copying a live main file alone can omit filings. Pair the snapshot with its protected object versions, key references and audit position. Encrypt and transfer it to separate approved storage. Schedule and monitor completed snapshots against the five-minute recovery objective. Restore into an isolated directory with dispatch disabled. Run `integrity_check` and `foreign_key_check`, verify the binding and protected references, then follow the [reconciliation procedure](technical-architecture.md) before resuming. Preserve the original until recovery is verified.

## 4. Adding PostgreSQL later

PostgreSQL is a future provider for deployments that need multiple writer hosts or exceed measured SQLite capacity. No PostgreSQL server, schema, driver or credentials are required for the default installation.

1. Implement `LedgerStore` in a separate module with its own schema, migrations, transaction handling, scoped access and backup procedure. Register `postgresql` only when available. Keep database-specific locking inside the module.
2. Run the same [acceptance tests](acceptance.md) against both providers. Use equivalent provider-specific tests for isolation, contention and consistent snapshots. Compare normalized decisions, receipts, duplicate prevention, audit ordering per binding and recovery under contention. With two hosts, verify that a global stop blocks new dispatch on both and that only one can acquire a given reservation.
3. For a planned migration, pause dispatch, drain writers, reconcile outstanding sends and take a verified snapshot. Import every binding, checkpoint, decision, reservation, operation key, external reference, control, quota and audit position. Preserve original identifiers and timestamps. Expire worker leases and require fresh authorization to dispatch.
4. Compare counts and digests by binding, verify pending and terminal operations, then switch the deployment setting with one authoritative writer. Retain the old store read-only. Once the destination accepts writes, rollback requires reconciling those changes before the old store can be used again.
