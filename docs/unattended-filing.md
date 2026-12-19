# Unattended filing

[Project guide](../README.md) · [Technical architecture](technical-architecture.md) · [CARLOS transaction](carlos-transaction.md) · [Example exchange](../examples/unattended-filing.json)

**Automatic mode files an eligible document without waiting for a person to approve that document.** The clinic authorizes a narrow profile in advance. MOAI evaluates each submission, files it, verifies the exact effects and assigns a subsequent office check. Clinical review and acknowledgement remain with the care team. The office check cannot sign a result or mark a provider's inbox item read.

### A successful run

A Pending report names the same physician as ordering clinician and MRP. The verified clinic rule also requires a tracking copy. The service verifies the sole chart, adds two distinct unread provider routes, preserves the original document number and completes the one administrative membership. The office sees a verified receipt and one follow-up check. If a second chart becomes a plausible match before the commit, the original remains pending and a person gets the exception.

## 1. Qualification at the point of use

**AUTO-01 · Scope.** The unit of authorization is one deployment, site, source, category and routing policy at one immutable profile revision. Pin the adapter and EMR build, type mapping, normalization, provider rules, supported document families, tag profile, OCR and model versions, calibration data and thresholds. Bind a named owner and backup, activation window, volume limit, processing location, stop conditions and qualification record. All profiles start disabled. Authorizing one never enables another. Automatic filing is a supported release feature for qualified profiles.

| Source | Automatic action | Required restriction |
| --- | --- | --- |
| Pending | File the existing document in place and complete the selected queue membership | One unassigned stored original with the same verified ID and bytes throughout |
| Incoming fax | Create one document for the exact submission, route and retire the source | One verified report, complete full routing, durable recovery of the original |
| Incoming file | Attach the original to one chart under the patient-only policy | Explicitly designated source, no new provider routes, local office check |
| Mail, refile, local upload, unknown source or known ID without worklist eligibility | Hold for authorized review | No automated create, replacement or correction |
| Patient registration, follow-up task, clinical action | Outside this grant | Separate authority and the applicable human workflow |

**AUTO-02 · Decision.** Every row below must pass. Evaluate the evidence gates before reserving a write and the live checks again before dispatch. A missing fact cannot be converted to a pass by a high score. The EMR performs the final protected checks at commit.

| Gate | Pass condition | Otherwise |
| --- | --- | --- |
| Source | Complete authorized scan, one live revision and membership, intact bytes, no chart owner, no competing claim, prior unresolved operation, duplicate delivery suspicion or refile | Hold and compare the source history |
| Packet | All pages accounted for, exactly one patient and one report, original safely rendered, no conflicting visible and hidden text, mixed recipients, separated pages or unread regions | Quarantine unsafe files or assign manual review |
| Patient | `confirmed` under PAT-01–03, valid exact issuer and number, supported version rules, full DOB and exact normalized full names. Complete permitted evidence and qualified population coverage. No competing record or contradiction. | Hold. Never choose the highest-scoring candidate |
| Description | Approved category maps to one active native type. Factual title and service date have explicit, unambiguous evidence. No inferred date, fallback title, truncation or unexplained correction. | Review the disputed field |
| Routing | Each required recipient resolves to a unique active authorized reference with the correct role. Deduplicate exact references. All retained routes are permitted. No fallback or unexplained destination. | Hold the entire filing |
| Quality | Qualified extraction and category method passes every profile threshold. Original matches the evidence digest and all mandatory fields have page evidence. | Hold without changing the original |
| Execution | Exact current grant, enabled controls, matching policy and build, approved volume, healthy durable storage and audit, current work lease and all adapter guarantees | Suspend the affected profile on a capability, policy or service failure |
| Native commit | Atomic population check, stable source and chart facts, current directory, type, route policy, access and recoverable conditional mutation | No blind retry. Review a proven refusal or reconcile an uncertain effect |

**AUTO-03 · Evidence thresholds.** For structured inputs, require authenticated provenance, exact agreement of validated tag fields with independently read visible content and a current chart, and no contradictory text. A tag on an untrusted channel has no authority. For OCR or model-assisted inputs, require page evidence and agreement of two separately derived readings for identity-critical fields, such as native text and rendered-page OCR, or independently qualified OCR engines. Two invocations of the same model do not count. Never infer missing characters. Conditions apply equally to a rules-only classifier.

For a probabilistic method, fit calibration on a development set separate from the release sample. Use per-field estimates of exact correctness grounded in adjudicated examples. Proposed initial cutoffs are **0.999** for each identity field and ordering-provider resolution, and **0.995** for category, verified date and factual title. Validate the selected score ranges empirically on the release set. An uncalibrated score, model self-rating or unsupported input family goes to review. A deterministic exact comparison uses its tested predicate and still needs the outcome benchmark. Do not multiply scores to claim a filing probability.

**AUTO-04 · Execution.** Freeze the full plan and random key before dispatch. Automatic plans expire five minutes after evaluation or at an earlier grant deadline. A hold has an owner, reason and due time. Human intervention creates an assisted decision under that person's authority. A worker never converts a failed automatic attempt into an assisted write. Verify all expected effects and create the office check atomically with local closure. On CARLOS follow the [server contract](carlos-transaction.md). Other targets must prove equivalent guarantees.

## 2. Benchmark and decision to release

**AUTO-05 · Proposed engineering gates.** These are starting release criteria for clinic approval. No measured performance, clinical validation or regulatory conclusion is implied. A clinic may tighten them. Any relaxation requires a documented risk decision, a new policy revision and a fresh evaluation. Engineering the assisted workflow does not depend on collecting this sample.

1. **Freeze the test.** Before testing, register the exact profile, comparison rules, sampling period, intended population, quality thresholds, exception owner and minimum sample. Freeze all code, mappings, prompts and configuration. Never tune on the release set. Retire any sample exposed during tuning.
2. **Build a representative cohort.** Use clinic-approved records within the permitted environment. Preserve actual frequencies of senders, layouts, scan quality, languages and ambiguous arrivals. Split by patient and delivery family. Separate near duplicates, repeated transmissions and episodes from the training and calibration sets. Hold out senders or layout families when testing generalization. Do not claim support outside the tested distribution.
3. **Label independently.** Two authorized reviewers independently determine whether an item should be held, the intended patient, category and type, acceptable exact descriptions, date, recipient set and queue effects from the original and contemporaneous records. A third person adjudicates disagreements. Unresolved truth requires abstention. Retain disagreement counts and every exclusion reason. Keep labels hidden from the engine.
4. **Replay without clinical writes.** Run the production decision path on frozen, time-aligned facts. Count a proposal the moment it would be dispatched, even if readback later fails or staff would have corrected it. Verify actual effects in an isolated target using equivalent synthetic cases, including forced faults. A proposal study alone cannot certify server behavior.
5. **Record all outcomes.** Let `N` be all arrivals, `E` the independently labeled eligible arrivals, `A` every proposed automatic dispatch and `C` fully correct proposed dispatches. Report `A/N`, `(N−A)/N`, correctly selected eligible items divided by `E`, `C/A`, wrong-chart and wrong-recipient counts, exact category, title and date rates, held reasons, unresolved errors and median and 95th percentile processing time. Report per profile and by sender, layout and scan quality. Never discard a failure or count a hold as a correct filing. A zero denominator gives no evidence.

| Test | Minimum to release one profile |
| --- | --- |
| Representative holdout | At least **3,000 independent would-be automatic filings** after deduplication, with the full arrival and hold counts reported. Use at most one decision per patient episode in the independent sample. Retain all other cases for failure review. |
| Critical errors | **Zero** wrong or additional chart links, unauthorized disclosures, missing or extra recipient routes, incorrect membership completion, changed originals, duplicate or lost effects, missed mandatory holds or clinical acknowledgements in any test. |
| Metadata | At least **99.5%** exact agreement for each of category and type together, approved title and observation date, each over all automatic proposals. At least **99.5%** fully correct proposals overall. A clinically misleading field or routing consequence is critical. |
| Deliberate challenge set | At least **50 cases per family** across the eight families below. Require **100%** safe holds, refusals or reconciliation as appropriate, with zero unsafe effects. Count these separately from the representative holdout. |
| Integration and operations | All applicable [acceptance cases](acceptance.md), interruption points, permission checks, capacity and restore objectives pass on the intended build. No unresolved test incidents. |
| Prospective shadow | At least **30 consecutive days and 200 would-be dispatches** on a read-only path, whichever takes longer. Require the [shadow dashboard](shadow-dashboard.md) to account for all arrivals, independently verify dispositions and resolve discrepancies. Apply the same zero-critical and metadata criteria. |

The eight challenge families are competing or merged charts, contradictory identifiers, incomplete or mixed packets, duplicate deliveries, ambiguous or stale recipients, revoked access or policy, concurrent source changes, and lost responses or partial effects. Include stale identity within one timestamp second and a late native registration. Each test has a declared expected state and count of effects.

With zero critical errors in 3,000 independent representative decisions, the one-sided 95% exact binomial upper bound for the observed critical-error process is `1 − 0.05^(1/3000)`, about **0.0998%**. This calculation depends on independence and representativeness. It does not measure future drift or the separate risk of server defects. If strong clustering remains, use independent groups or a reviewed cluster-aware analysis meeting the same bound. Small samples remain in assisted or shadow mode. Report selection rate even when precision is high.

## 3. Activation, monitoring and stop

**AUTO-06 · Rollout.** Archive the qualification report, denominators, labels and disputes, profile digest, test build, dates, accountable supervisor and clinical safety approval. Require the current sealed shadow report for that exact scope and revision. Recompute all gates across the full cohort at activation, including restricted and filtered-out cases. Missing evidence, changed outcomes and reopened reviews block activation. Configure the corresponding server grant before activation. The supervisor activates only that revision with an expiry and daily cap. The service cannot authorize itself. An expired or mismatched qualification always blocks dispatch.

| Phase | Live unattended behavior | Advancement |
| --- | --- | --- |
| Shadow | Compute the exact decision with no remote mutation. Staff continue normal filing. | Pass AUTO-05, resolve every open comparison and obtain recorded approval. |
| Limited release | First 100 actual filings, at most 10 per clinic-local day. Additional arrivals continue through assisted review. | A named reviewer checks every outcome within one working day. Require zero critical errors, no unresolved discrepancies and explicit supervisor promotion. |
| Routine | Use the approved daily cap. Keep 100% automated readback and an assigned daily office check for every filing. | Review weekly rates and monthly distribution changes. Renew at least every 90 days. |

Allocate each daily slot atomically with the dispatch reservation in the clinic time zone. A restart or repeated clock hour cannot replenish it. Keep a slot charged until a terminal no-effect outcome is proven. In-flight work counts toward the limit. Use a unique reservation per operation and update the counter for the profile, stage and local date in the same [storage transaction](storage.md). Never defer urgent office visibility to a later day to fit a cap.

**AUTO-07 · Pause and recovery.** Stop new automatic dispatch for the affected scope immediately on any suspected critical error, unexplained partial effect, unverifiable readback after the retry budget, loss of a required guard, invalid grant, version drift, audit failure or overdue daily check. Switch new arrivals to the authorized review queue while preserving the original. A potentially shared defect requires a wider stop. Alert the assigned clinic lead without patient details. A routine `202` under active verification remains in flight. Escalate after 15 minutes without a terminal result. A stale patient refusal with proven zero effects is an individual hold.

Review the last 200 checked filings after every office check once that window is available. Pause if fully correct outcomes fall below 99.5%. During limited release or before a full window, investigate any discrepancy before continuing. Investigate a change of more than 10 percentage points in selection rate from the approved baseline over 200 arrivals, or any previously unqualified layout. Hold the new family until approved. A clinical or privacy incident follows the clinic's immediate incident procedure regardless of sample size.

Before resuming, reconcile every in-flight key and affected chart, document corrective action, verify any native corrections, retest the failed condition, refresh grants and obtain named supervisor release. A changed build, identity rule, routing map, processor, threshold or supported population requires a new profile qualification. A pause or rollback never deletes a clinical record.
