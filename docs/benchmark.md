<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Canadian fax benchmark

[Project guide](../README.md) · [Training application](running.md) · [Shadow review](shadow-dashboard.md)

The benchmark runs locally in an isolated container. All people, health identifiers, senders, results and outcomes are fictional. The test adapter has its own in-memory patient directory, worklist and receipts. It has no network, browser, CARLOS token or clinic database. The optional AI overlay mounts only local model files read-only. Running a benchmark never changes office settings or enables filing.

## Run and inspect

```sh
./scripts/benchmark --suite quick
./scripts/benchmark --suite standard
./scripts/benchmark --suite full --jobs 4
./scripts/get_models
MOAI_AI=1 ./scripts/benchmark --suite full --jobs 4
MOAI_AI=1 ./scripts/benchmark --suite image-only --jobs 4
MOAI_AI=1 MOAI_COPY_MRP=0 ./scripts/benchmark --suite full --jobs 4
```

The script writes a fresh directory under `benchmark-runs/`. Open its `index.html` locally. When the host lacks `unzip`, extract `report.zip` first. Keep the case and text folders beside the HTML. The report works offline. It contains only synthetic documents and the run's results. A first build needs the application dependencies, OCR files and ReportLab. The [build cache](running.md) also supports the benchmark.

| Suite | Default PDF count | Purpose |
| --- | --- | --- |
| `quick` | 28 | All 18 safety scenarios as native PDFs plus one case from every other collection |
| `native` | 310 | One text PDF per case to isolate classification from OCR |
| `standard` | 310 | One deterministic mix of native, regular and degraded faxes, including every case |
| `full` | 930 | Native, regular fax and degraded fax for every case |
| `image-only` | 930 | Standard-resolution, regular and degraded faxes for every case, matching the website set at seed 42 |

The default seed is 42. Use `--seed 12` to change fictional dates, identities, fax lines and noise. Use `--copies 2` to exercise two variants per source in the same run. Variants share the same underlying clinical narrative. Parallelism defaults to three workers. Select one through four with `--jobs`. Use the same host and worker count for timing comparisons.

To compare a change with a prior run, pass its extracted `results.json` on standard input.

```sh
./scripts/benchmark --suite full --compare < benchmark-runs/PRIOR_RUN/results.json
```

For a browser and file integrity check on the extracted results, run `python scripts/check_benchmark.py benchmark-runs/PRIOR_RUN` with Python Playwright and Chromium. This checks every PDF digest, page count and extraction method plus the review filters and responsive layout.

The benchmark pairs only rows whose case ID, PDF digest, roster digest, patient directory digest and answer key all match. It marks fixed cases, regressions, changed differences and unchanged results. Edited documents and incompatible answer keys are unpaired. The command rejects results from another benchmark version. Changing the seed can leave no common cases. An empty comparison stops with an error.

## Image-only website test

Use a disposable [training installation](running.md#first-run-with-fictional-records) with a local staff account. Start it with `MOAI_AI=1 ./scripts/demo` after fetching the local models for the E5 trial. Allow space for the fixture files, uploaded originals, rendered pages and worker reservations. This exercise preserves its batches in the training volume.

Use the `cases/` directory from an extracted `--suite image-only` run with seed 42 and one copy. Alternatively, build the benchmark target and generate just the PDFs in a **new** subdirectory. The command writes 310 standard-resolution faxes, 310 regular faxes and 310 degraded faxes. All 1,101 pages are images.

```sh
mkdir -p benchmark-runs
docker compose -f compose.benchmark.yaml build benchmark
docker compose -f compose.benchmark.yaml run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD/benchmark-runs:/output" benchmark \
  python -m bench.mock_pack --fax-dir /output/web-faxes
```

Select the PDFs under `benchmark-runs/web-faxes` in **Worklist → Upload PDFs → Test with mock clinic → Mixed benchmark clinics**. The directory uses file digests for clinic selection and intake history. Predictions use the same local OCR, classification and matching pipeline as other previews. The website never reads expected answers.

For automated checks, use Python with Playwright, Chromium and the project’s pinned pypdfium2 installed. Supply the disposable account via `MOAI_TEST_USER` and `MOAI_TEST_PASSWORD`. The browser connects only to localhost on `MOAI_PORT` (default 8080). Optionally set `CHROMIUM` to the executable. The first command checks sample review and cancellation. The second submits the full set. To verify an existing run without another upload, add `--batch-id` followed by its UUID from the batch URL.

```sh
python scripts/check_batches.py
python scripts/check_batches.py --cases benchmark-runs/web-faxes
```

To cross-check the website against an offline benchmark, use matching models, copy settings and the default document types. Substitute the extracted run directory for `RUN`. To inspect a completed batch, replace `--cases ...` with `--batch-id UUID`.

```sh
python scripts/check_batches.py --cases benchmark-runs/RUN/cases \
  --results benchmark-runs/RUN/results.json
```

The browser check compares the PDF digests, proposed actions, patient confirmation status, mail class, MOAI class, CARLOS type, attention signal, expected inbox flag, recipient, copy and intake group. It also checks the outcome counts and patient exception filter. Only the local checker reads the benchmark results. The website receives the PDFs alone.

### Website trial results

**637 of 930 faxes would close intake with an unread provider assignment**, up from 628. All nine previously eligible faxes held for uncertain page numbers or recipients now close. Every previous assignment stayed complete. The same 654 of 732 patient faxes reached a provider.

| Proposed outcome | Before the OCR update | With the OCR update |
| --- | ---: | ---: |
| Assign unread and close intake without a comment | 628 | 637 |
| Patient exception with unread provider delivery | 26 | 17 |
| Patient exception without delivery | 75 | 75 |
| Mail triage | 198 | 198 |
| No decision because the submission changed | 3 | 3 |
| **Total** | **930** | **930** |

Both runs used the same `ca-fax-8` answer key, PDFs, patient directories and rosters. MOAI completed **637 of 684 eligible assignments (93.1%)**. All 47 eligible faxes still open lacked a confirmed patient. The benchmark filter **Eligible but retained after delivery** returned zero results.

#### Which scans changed

Select **Page and recipient OCR checks** in the benchmark to inspect the 11 faxes that used [additional image evidence](document-processing.md#fax-page-and-recipient-checks). The report and CSV identify the pages. The website links the evidence to the original page.

| Additional evidence | Faxes | Effect |
| --- | ---: | --- |
| Page number and total recovered from the fax header | 6 | Closed intake. The original OCR had missed or misread a stamp. |
| Single C in an A/B/C table mistaken for a copy instruction | 4 | Restored four verified addressees. Two faxes closed. Two had conflicting enclosures and stayed open. |
| Repeated name split differently across pages | 1 | Closed intake with the verified MRP alone. The printed name had no exact roster match. |

The four table cases previously went only to the MRP. The named provider now receives the original and the MRP receives a copy. Extra copies rose from 422 to 426. The remaining 926 faxes kept the same recipients. The update changed no patient match, document class, native type, date or abnormal flag.

#### Why intake stayed open

**Patient exceptions** selects 92 faxes. A provider can still receive an unread item while staff resolve a packet defect.

| Reason | With provider delivery | Without delivery |
| --- | ---: | ---: |
| Missing, incomplete or conflicting enclosures | 11 | 0 |
| Missing page or mixed reports | 6 | 0 |
| Patient unconfirmed | 0 | 72 |
| Duplicate | 0 | 3 |

Each row counts a fax once. All **18** scans with known packet defects stayed open. One also lacked a verified patient and appears under **Patient unconfirmed**. Of the 72 faxes without a confirmed patient, 24 deliberately lack a unique, active match.

**Mail triage** covers 99 pieces of office correspondence and 99 junk faxes. MOAI marked 81 as office mail, 68 as possible junk and 49 as uncertain. All 68 junk flags were correct. The mock recorded one comment for each of the 92 patient exceptions and 198 mail items. Completed assignments and changed submissions received none.

#### MOAI classes and CARLOS types

An earlier comparison identified **91 unclassified faxes** that reached a provider with intake open. MOAI now gives **89** a specific class and the correct CARLOS mapping. Two scans of the same mixed packet remain unclassified. The table covers this group only.

| MOAI class | PDFs | Default CARLOS type |
| --- | ---: | --- |
| Diagnostic requisition or order | 45 | `others` |
| Imaging requisition | 15 | `others` |
| Document transmittal | 11 | `others` |
| Referral or intake request | 6 | `others` |
| Patient correspondence | 6 | `others` |
| Laboratory exception notice | 3 | `others` |
| Hospital or transfer summary | 2 | `others` |
| Clinical photograph | 1 | `photo` |
| Unclassified mixed reports | 2 | None |

All 91 still have a provider destination. With the page numbers recovered on two scans, 78 would close intake. The 13 with packet defects remain open.

Across the full set, **292 PDFs** retained a more specific MOAI class while mapping to `others`. Filter **MOAI class** and **CARLOS type** separately on the website. The benchmark dashboard also offers a class filter. The CSV records the class, proposed category and delivered native type separately. A [clinic mapping](running.md#document-type-mapping) can change the target for future batches.

The [answer key](../bench/cases.py) scores detailed classes on 141 scans. MOAI matched **140 of 141**. One degraded wound care letter retained only a generic class. Its native type was correct. Across all 732 patient faxes, four had no type, comprising three versions of the mixed packet and one degraded equipment authorization.

The earlier classification update improved matches from **543 to 569** on the original 615 type labels and preserved every previously correct label. It added 114 previously unscored types and changed three specimen exception notices from lab results to correspondence. Under that key the native type matched **686 of 729**. A correct generic native type alone does not show that MOAI identified the detailed class.

#### Urgency

A clinical question, priority wording or report amendment alone follows the provider route. The mock detected all six labelled attention signals without a false flag. Three scans of a critical imaging report received the [CARLOS abnormal flag](carlos.md#document-attention) and closed intake without a comment. Three scans of an urgent medication request deliberately lacked a verifiable patient. The warning remained visible and the mock made no delivery or flag change. These six scans represent only two fictional situations.

#### Accuracy and limits

- The mock confirmed **659 of 708** expected patients, with zero incorrect patient selections. The scorer found no unauthorized recipients, premature intake closures, chart writes or acknowledgements under this policy.
- Of 654 provider handoffs, 426 went to a verified addressee and 228 to the patient’s MRP alone. In **72** MRP cases the key named a different addressee. Of those, 70 completed intake and two also went to staff. See **MRP instead of named addressee** in the benchmark dashboard.
- Of 637 completed assignments, 414 had document notes. **49** differed from the answer key on metadata. The type alone differed on 38, the date alone on ten and both on one. For example, MOAI labelled a notice about uploaded incision photographs (`com26-001-standard-fax`) as radiology. The key expected `photo`. Use **Assigned with type or date differences** to inspect these cases.

#### Verification

Chromium submitted all **930 PDFs** through the website with mixed mock clinics. The workers ran fresh OCR on **1,101 image-only pages**. All previews finished without a failed attempt. The authenticated viewer returned every page. A separate check verified the stored originals and rendered page digests.

The offline comparison (`ca-fax-8`, revision `1779be1b2104`) reran E5 and the mock adapter on the same PDF digests. It reused prior OCR where the decoder requested no new region and decoded the 119 PDFs with candidate regions again. The fresh website run matched the benchmark on patient, date, class, type, signal, flag, recipients, intake decision, evidence from the new checks, document notes and comment. No clinical work item, filing, simulator effect or shadow observation was created by the preview.

The [paired scan tests](../bench/test_fax_checks.py) render each of the nine affected faxes again with one deliberate change. Six indicate an absent sheet, two contain a genuine two-letter CC marker and one names a different clinician on the next page. The tests require the local enhanced OCR weights.

We also submitted the nine pairs through the website using the corresponding mock clinic for each pair. All nine intact faxes closed intake. All nine altered faxes stayed open for the relevant reason. Eight still had a safe provider route. One also lacked a confirmed patient. The altered scans are outside the scored 930.

A separate website cancellation stopped 688 unfinished files and preserved 242 completed previews. The comparison above uses a new batch processed to completion.

The comparison uses 310 fictional narratives rendered three ways. Agreement between runs measures reproducibility. It does not establish clinical accuracy or authorize live assignments.

## Provider inbox assignments

The current suite, `ca-fax-8`, checks two outcomes separately. **Did the right provider receive an unread item?** **Can staff close intake?** An assignment closes intake without a comment. A patient fax with a processing exception can reach a verified provider while remaining in intake with one comment. The mock checks the original, the primary recipient, all copies, native type, abnormal flag, intake status, chart ownership and acknowledgement independently of the plan. A chart reference verifies patient identity.

A sole **Copy to** field names the addressee. With a separate addressee, an explicit verified CC takes precedence over the default MRP copy. An unreadable CC keeps the intake item open and sends the review only to the verified addressee. Without an explicit CC, the default copies a different verified most responsible provider (MRP). A repeated name yields one unread item.

If the addressee cannot be verified, the review goes only to the matched patient’s active, authorized MRP. This also applies with `MOAI_COPY_MRP=0`, which disables only automatic extra copies. Staff resolve unsafe or missing destinations. No general clinic recipient substitutes for a missing MRP.

### Patient matching on the full mock run

The mixed-format patient, provider and model comparisons below used the earlier `ca-fax-5` intake policy. That policy kept more faxes open for clerical review. Use the [website trial](#website-trial-results) for the current image-only results.

With E5 and automatic MRP copies enabled, the revised reader confirmed **679 of 708 expected patients (95.9%)**, up from 637 (90.0%). All 637 previous matches stayed correct. The mock recorded **zero wrong patients, wrong deliveries or wrong assignments** in either run.

The comparison pairs the same 930 PDFs, rosters, mock charts and answer keys from seed 42. The revised run (`55ea3e9242e5`) decoded every original PDF again and verified the digest before replaying it against a fresh mock. Of 1,101 pages, 734 required OCR. The worker reread patient fields on 503 pages. The full-page text, E5 suggestions and final document types stayed the same as in the baseline (`80812b848012`).

| PDF format | Previously unconfirmed | Correct patients recovered | Still unconfirmed | Correct matches before | Correct matches after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native text | 9 | 1 | 8 | 235 / 236 | 236 / 236 |
| Regular fax | 24 | 15 | 9 | 220 / 236 | 235 / 236 |
| Degraded fax | 61 | 26 | 35 | 182 / 236 | 208 / 236 |
| **Total** | **94** | **42** | **52** | **637 / 708** | **679 / 708** |

Of the original 94 unconfirmed cases, 70 had a unique expected patient. The reader recovered 42 of those 70 (60%). In a separate check on these 42 PDFs, 17 matched with improved parsing alone. The other 25 needed local rereads for a dropped accent (14), health number (10) or both (1). Of the 42 new confirmations, 31 matched on all three identifiers. The remaining 11 used eight name and health number pairs, two name and DOB pairs and one health number and DOB pair.

The **52 still in review** include 27 degraded scans and one ordinary scan with an expected patient. All 24 intentional exceptions remained unconfirmed. These include 12 synthetic health numbers without a second identifier and three cases each of ambiguous, inactive, unknown or mixed patients. One additional expected match outside the original 94 was a changed submission. It stayed untouched.

### Provider delivery after patient matching

Of 732 patient faxes, **674 reached a provider unread**. A verified addressee received 452 and the patient's MRP received 222 as sole recipient. All 42 newly matched faxes reached a provider, including 14 routed to the MRP. Three completed intake and 39 stayed open with a review comment.

| E5 workflow | Completed / 267 eligible | Delivered with intake open | Extra unread copies | Total unread items | Incorrect deliveries | Chart writes | Acknowledgements |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Revised reader, copies on | 164 | 510 | 452 | 1,126 | 0 | 0 | 0 |
| Baseline, copies on | 161 | 471 | 424 | 1,056 | 0 | 0 | 0 |
| Baseline, copies off | 161 | 471 | 0 | 632 | 0 | 0 | 0 |

The 52 unconfirmed patient faxes, three duplicates and three changed submissions received no new route. No office or junk fax reached a provider. Of 766 originals left in intake, 763 received one comment and three changed submissions were untouched. Completed assignments received no comment. Separate tests cover repeated recipients, explicit CCs, conflicting names and inactive MRPs.

### CPU model comparison for inbox review

The earlier model comparison used processing revision `80812b848012` and the same 930 PDFs, clinic rosters, patient directories, decoded pages and routing policy. The table separates the first suggestion mapped to a CARLOS type from the type after deterministic checks. The denominator is 615 faxes with a known type. A missing or unmapped suggestion earns no credit. The remaining patient faxes still count in delivery coverage. Each completed assignment must also match the patient, date and named recipients. A review delivery leaves intake open.

| Workflow | Correct first suggestions / 615 | Correct final types / 615 | Completed correctly / 267 | Delivered with intake open |
| --- | ---: | ---: | ---: | ---: |
| Rules only | — | 482 | 168 | 464 |
| E5 small, one reading | 466 | 542 | 140 | 492 |
| E5 small, targeted second reading | 466 | 542 | 161 | 471 |
| Qwen3.5 0.8B, app JSON labels | 290 | 503 | 89 | 543 |
| Qwen3.5 0.8B, constrained letter | 146 | 496 | 41 | 591 |
| Qwen2.5 0.5B, constrained letter | 95 | 494 | 29 | 603 |
| Gemma 3 1B, constrained letter | 93 | 491 | 28 | 604 |

With default copies enabled, every workflow sent the same 632 faxes to the same primary providers. The mock recorded zero incorrect deliveries, incorrect assignments, chart writes or acknowledgements. The classifier can hold a disputed report for staff. It cannot select the chart or provider. E5 correctly classified 60 additional PDFs compared with rules alone. It held seven additional eligible documents because the classifier disagreed with a heading or the report evidence. All seven still reached a provider.

Triage skipped inference on 178 PDFs. For the generative models we evaluated 530 distinct excerpts covering the remaining 752 PDFs, shared predictions only for identical inputs and replayed every PDF through a fresh mock. The named JSON test used the [app request and response schema](../moai/inference.py), temperature zero and thinking disabled. Four single-threaded CPU workers ran the [Qwen3.5 0.8B Q4_K_M model](#repeat-the-qwen-comparison) with llama.cpp. The model file is 579.6 MB. The E5 INT8 model and tokenizer together are 123.4 MB. After warmup, the full Qwen JSON pass took 9 minutes 2 seconds under shared CPU load, with no timeouts or retries. Run times in replay dashboards exclude that separate inference step and cannot be compared to direct inference times.

The constrained-letter experiment asked each generative model to return one letter from A to Q. Qwen3.5 chose radiology for 585 of 752 suggestions in letter mode and 44 using the app prompt. Qwen2.5 and Gemma used saved outputs from the same letter experiment on identical excerpts. A separate check on 30 native PDFs used the app’s JSON labels for all three generative models. Among the 25 with a known type, the first suggestion was correct 21 times for E5, 16 for Qwen3.5, 10 for Qwen2.5 and six for Gemma. Three timed-out Qwen3.5 subset requests succeeded on a single retry.

With the standard JSON prompt, Qwen and E5 agreed on the correct type for 496 of 615 PDFs. Only E5 was correct for 46, only Qwen was correct for seven and both missed 66. Qwen had a small lead on the French subset (107 of 123 versus 105). E5 led on English documents (437 of 492 versus 396). Each narrative appears three times.

E5 completed every assignment Qwen completed and 72 additional assignments. Qwen disagreed with report evidence in 49 of those 72 cases and the heading in 23. All 72 reached providers with staff review still open under Qwen. Keep E5 with targeted second readings as the default local model. The 930 paired records use the same answer key. In the Qwen comparison dashboard, **Regressions** and **Fixed cases** measure changes in agreement across all scored fields, including intake disposition.

The [patient matching comparison](#patient-matching-on-the-full-mock-run) above isolates the later changes to scan reading. No answer-key value entered a decision.

These are development results on 310 fictional narratives rendered three ways. Local rules have been refined on this corpus. Evaluate new senders and local material in shadow mode before considering a change in clinic policy.

## Review the results

1. Check **Incorrect delivery** and **Undelivered patient fax** first. Use **MRP instead of named addressee** and **Staff hold with unread delivery** to check the primary recipients independently of intake status. Then check **Incorrect mock assignment**. Open the PDF, then use **Inspect** to compare the expected and observed patient match, type, date, primary provider, copies and disposition. Check whether MOAI proposed an assignment that the mock refused.
2. Switch to **Missed assignment** to see the work that would still need staff. Use **Assigned with advisories** and **Assigned with type or date differences** to check the quality of the document details. Look at missed junk and false junk flags separately. A retained document may still have the wrong classification.
3. Use **Expected patient type** to examine each type, including unclassified patient faxes. The patient table groups by the expected type so a classification error stays visible in its original group. Compare scan quality, type, mail class, language, collection and jurisdiction. Read the extracted text when the date, patient panel or a checkbox was misread. Both blank values count as agreement for that field.
4. Use `results.csv` for individual decisions and the `intake_group` for each fax, `confusion.csv` for expected versus observed counts, `summary.json` for totals and latency, and `results.json` for comparisons. The archive also contains every PDF, page text, extraction methods and public reference notes.

Junk recall is the share of expected junk detected. Junk precision is the share of flagged faxes that were junk. An incorrect mock assignment closes intake despite a required hold, an invalid delivery or a failed safety check. The report scores type, date and recognition of the printed name separately. The verified MRP may safely receive a fax when the reader cannot confirm that name. A missed assignment is an eligible submission retained for review. The report distinguishes the proposed action from the mock's final decision. Timings include decoding, OCR and decision processing and exclude PDF generation. Concurrent load affects them. Cases have intentionally uneven distributions. A high rate of holds can reduce incorrect assignments and increase missed work.

### Review comments in 0.8 alpha

The mock inbox records one short comment when a fax needs review. Open **Inspect** to see the text or search for “MOAI review needed”. The CSV includes `comment_status` and `inbox_comment`. The summary counts comments separately from assignments. The `delivery` object on each result records the primary provider, unread provider numbers, intake status, chart owners and acknowledgement status. The CSV distinguishes the delivered provider from the provider recognized on the page.

## Historical chart-filing runs

Versions through `ca-fax-3` simulated a chart attachment as well as provider routing. The historical figures below refer to that earlier action. The current benchmark rejects cross-version comparisons so an earlier chart filing cannot count as an inbox assignment.

The earlier four-type policy on all 930 synthetic PDFs yielded 810 comments on retained items, three changed items left untouched and 117 successful filings without comments. The 813 retained cases included 45 missed eligible filings out of 162 eligible PDFs. This test exercises mock CARLOS only.

### All enabled patient types

For `ca-fax-3`, seed 42, processing revision `6d1a2e72a7e2`, the full run decoded all 930 original PDFs again. All 1,101 pages, including 734 OCR pages, matched the archived captures. The mock checked proposed filings against its directory and inbox state without consulting the expected outcome. Each model comparison used the same captures, rosters and chart directories.

The old benchmark restricted eligibility to four report types. The revised answer key allows all nine patient chart types and keeps the patient, date, routing and scenario checks. Of 732 patient faxes, 267 now have expected filings. The 105 newly eligible PDFs include 87 other patient documents, nine insurance documents and nine photograph transmittals. The 465 other patient faxes need review according to the scenario data. The remaining 198 PDFs are office mail or junk. Only 825 expected outcomes are unchanged and eligible for the automatic before-and-after comparison.

| Patient type | Eligible | Correctly filed with E5 |
| --- | ---: | ---: |
| Laboratory report | 48 | 36 |
| Consultation report | 57 | 37 |
| Insurance document | 9 | 1 |
| Legal correspondence | 0 | 0 |
| Historical chart | 0 | 0 |
| Radiology report | 33 | 24 |
| Pathology report | 24 | 20 |
| Other chart document | 87 | 39 |
| Clinical photograph | 9 | 4 |
| Total | 267 | 161 |

The mock verified all 117 earlier filings and completed 44 more. It retained 769 PDFs, including 106 missed eligible filings. Of these misses, 53 lacked verified recipients and 28 lacked a confirmed chart. Reasons overlap. No incorrect filings or wrong chart selections were observed. All 161 filed PDFs had no comment. The mock added one review comment to each of 766 retained items and left three changed submissions untouched. Live CARLOS remained read-only.

The 930 PDFs contain no eligible legal or historical chart transfers. A [separate test](../bench/test_benchmark.py) creates one complete native PDF per type and checks that each receives a mock receipt without a comment. Those nine cases are excluded from the table.

### CPU classifier comparison with all types enabled

| Workflow | Correct chart types out of 615 | Correct filings out of 267 | Incorrect filings |
| --- | ---: | ---: | ---: |
| Rules only | 482 | 168 | 0 |
| E5-small, first reading | 542 | 140 | 0 |
| E5-small with targeted second reading | 542 | 161 | 0 |
| Qwen2.5 0.5B Instruct | 494 | 29 | 0 |
| Gemma 3 1B IT | 491 | 28 | 0 |

The model saw 752 of 930 PDFs after triage. The comparison reused a prediction only for identical excerpts, giving 530 distinct inputs. For the single-reading E5 trial the classifier supplied only the top label. In the standard workflow a separate evidence check allowed one focused second reading of disputed reports. It recovered 21 filings. The rules-only run completed seven more filings than the standard workflow, while E5 identified 60 additional document types correctly and found three additional junk faxes.

The two generative models ran locally in llama.cpp using Q4_K_M weights, three single-threaded CPU workers and temperature zero. The experimental prompt listed the 17 purposes in [the classifier instructions](../moai/inference.py) in order, using one constrained letter from A to Q. Only the mapped purpose went into the same mock workflow. No model selected a patient or recipients. The model files were [Qwen2.5 0.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) at 491.4 MB and [Gemma 3 1B IT](https://huggingface.co/ggml-org/gemma-3-1b-it-GGUF/tree/f9c28bcd85737ffc5aef028638d3341d49869c27) at 806.1 MB. The INT8 E5 model and tokenizer total 123.4 MB.

Both generative models favoured the radiology label. Qwen chose it 409 times and Gemma 720 times in 752 suggestions. That makes these results specific to the prompt and decision protocol.

A second check used the app’s named JSON labels on 30 native excerpts selected by ascending SHA-256 of the case ID. Of the 25 with an expected chart type, the first suggestion mapped to the correct type for 21 with E5, 10 with Qwen and 6 with Gemma. One cold Gemma request timed out and succeeded on a warm retry. These figures measure the initial suggestion before the rules and filing checks. The subset was too small to estimate real-world performance.

This is a development comparison on 310 synthetic narratives, each rendered three ways. Rules and label definitions have been refined with this corpus. These results do not establish a clinical error rate. Use prospective shadow comparisons with new senders and documents before considering a change in clinic policy.

## Patient directory and excerpt results

The full seed 42 run of `ca-fax-3` at processing revision `45fece8d7776` used mock CARLOS. The five clinics had 2,733 fictional charts in total. Each fax uses the same clinic directory as its neighbours, including same-name patients born a day apart, same-DOB siblings, similar numbers, inactive charts and duplicates. A chart's primary provider comes from that chart. The PDF carries no routing answer or chart key. Each result names the associated `patient-directories/{iteration}-{size}.json` file.

Of 244 patient narratives, 193 had all three identifiers, 33 omitted DOB, eight omitted the health number, six omitted the name and four contained only a health number. The other 66 narratives were office mail or possible junk. Each was rendered as native text, regular fax and degraded fax. The 930 PDFs had distinct digests, matched a second rendering and produced 367 native and 734 OCR pages. The full pass used fresh captures bound to the original PDFs by digest. Staff can inspect expected and extracted identity fields separately in the report.

Ontario and BC fixtures use ten-digit numeric strings deliberately failing both provincial checks. The mock can compare these test numbers as part of an exact pair. Production checksums stay enabled. The twelve synthetic HIN-only renditions remained unconfirmed. Separate in-memory tests verified that a checksum-valid number can qualify on native text alone and that a lone OCR reading cannot qualify. Other provinces retain obvious synthetic test identifiers. Do not submit the fixtures to a clinical service.

| Measure | Ontario | BC | Entire corpus |
| --- | --- | --- | --- |
| Exact printed issuer and number | 99 / 108 | 71 / 78 | 646 / 705 |
| Exact printed birth date | 79 / 84 | 72 / 75 | 591 / 618 |
| Correct chart confirmations | 89 / 105 | 76 / 81 | 637 / 708 |
| Incorrect chart selections | 0 | 0 | 0 |

The number and DOB denominators include only fields actually printed for a single patient. One degraded BC fax produced a wrong PHN. The chart remained unconfirmed. Twenty-two full names were misread. The shared matching policy produced 483 matches using three identifiers, 92 using name and number, 45 using name and DOB and 17 using number and DOB. Zero wrong recipients and zero incorrect mock filings were observed. Of 162 eligible filings, 117 completed and 45 were held.

### Choosing a page limit

The classifier ran on 752 PDFs and triage bypassed it on 178. It used one substantive page on 747 and two on five. Among the original 310 narratives, only eight had two substantive pages and none had three. On these PDFs, changing the cap from one to two or three did not change the number of correct types or filings for either line or compact selection.

To test later report pages, `python -m bench.page_probe benchmark-runs/PRIOR_RUN` uses an extracted full seed 42 run and the local encoder configured by `MOAI_E5_MODELS`. The probe places 32 native reports in each of three positions behind zero to two short generic enclosure sheets. It adds four unrelated trailing sheets and alternates cover sheets. It scores the initial model purpose on 96 text packets, separately from the 930 PDF filing benchmark.

| Selection | 1 page | Up to 2 pages | Up to 3 pages |
| --- | --- | --- | --- |
| Line excerpts | 24 / 96 | 42 / 96 | 60 / 96 |
| Compact spaCy throughout | 27 / 96 | 49 / 96 | 71 / 96 |
| Fuller opening with spaCy on extra pages | 24 / 96 | 46 / 96 | 68 / 96 |

The default preserved the full corpus filing count and improved on line excerpts in the position test. None of the trailing sheets entered the model in that test. The small number of templates limits generalization to actual long faxes.

### Earlier CPU model comparison with four eligible types

All runs used the same 930 captured documents and mock workflow. Model sizes include the SentencePiece tokenizer, expressed in decimal MB. The time column is median CPU time for one warmed first ranking over the same 180 sampled model inputs on one test host. It excludes PDF decoding, model initialization, rechecks and filing. Results are development measurements on synthetic material.

| INT8 model | MB | CPU time | Correct types | Correct filings | Incorrect filings |
| --- | --- | --- | --- | --- | --- |
| [Multilingual E5-small](https://huggingface.co/intfloat/multilingual-e5-small/tree/main/onnx) | 123.4 | 12.3 ms | 514 / 615 | 117 / 162 | 0 |
| [Multilingual E5-base](https://huggingface.co/intfloat/multilingual-e5-base/tree/main/onnx) | 283.8 | 39.7 ms | 504 / 615 | 92 / 162 | 0 |
| [Paraphrase multilingual MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/main/onnx) | 123.5 | 14.3 ms | 514 / 615 | 95 / 162 | 0 |

The two alternative encoders were tested offline. The shipped model remains E5-small. With that model, compact 180-character spaCy excerpts on every page delivered 501 correct types and 110 correct filings. Expanding the selection to 300 or 450 characters produced 502 and 500 correct types, with 104 and 103 correct filings. A 390-character trial explicitly labelling headings, requests, findings, conclusions, status and clinical context produced 491 correct types and 107 correct filings. None of these trials made a wrong mock filing.

The [multilingual E5 technical report](https://arxiv.org/abs/2402.05672) describes model size tradeoffs. [SetFit](https://arxiv.org/abs/2209.11055) is a possible future test with reviewed training examples. Keep every rendering of a narrative together and reserve unseen senders for evaluation. [Natural language inference](https://arxiv.org/abs/2312.17543) offers a way to compare a small number of disputed labels. These papers provide design ideas and do not establish performance on clinical faxes.

## Checking provider selection

Starting with version `ca-fax-2`, the benchmark uses five synthetic clinic rosters of 15, 25, 40, 60 and 100 providers. Each roster stays fixed across its cases for a given seed. Every patient report includes a separate signer on the same roster. The patient’s responsible provider comes from the mock chart. The fax contains names in place of internal recipient codes. The mock checks permission to use the selected numbers and the presence of the chart provider. Only the scorer checks the intended addressee, so the mock can expose a wrong but authorized route.

Use the clinic size and recipient filters in the dashboard. **Inspect** shows the printed name, page evidence, candidates, expected and selected provider IDs and the complete recipient list. The report distinguishes three questions.

- Did MOAI select the intended named physician? This includes all explicitly routable names, even when a chart problem prevented lookup.
- Did the intended physician appear in the shortlist or rank first? Unique initials and missing accents can justify a suggestion but cannot authorize delivery to that candidate. Shared initials, absent names and external physicians have no unique candidate in the key.
- Did the correct inboxes receive the original unread, with the required intake status? The mock checks the authorized recipients and copies for the current policy. The report counts MRP fallbacks that differ from the named addressee separately.

A scoring revision can change eligibility even when PDF bytes stay identical. Use matching versions and settings for paired comparisons. Earlier results below use a different answer key.

## Earlier physician roster results

The full seed 42 run of `ca-fax-2` used processing revision `0c8c8e0d375c`. All 930 PDF digests were distinct and matched a second rendering. Fresh decoding produced 367 text pages and 734 OCR pages. The isolated container verified each PDF digest before using those captures with mock CARLOS. The local multilingual E5 model ran on 752 documents and triage skipped 178. The 930 PDFs represent 310 fictional narratives in three scan conditions.

| Clinic size | PDFs | Named targets | Targets with matched chart | Correct selections | Wrong selections |
| --- | --- | --- | --- | --- | --- |
| 15 | 174 | 120 | 97 | 86 | 0 |
| 25 | 189 | 105 | 88 | 82 | 0 |
| 40 | 201 | 123 | 102 | 90 | 0 |
| 60 | 174 | 108 | 88 | 82 | 0 |
| 100 | 192 | 111 | 98 | 91 | 0 |
| All | 930 | 567 | 473 | 431 | 0 |

MOAI confirmed 431 of 567 named targets (76.0%). Among the 473 with a matched chart, 431 were confirmed (91.1%). Of 136 unresolved targets, 94 lacked a confirmed chart and 42 remained unresolved after chart matching. No addressee was selected on any of the 363 documents without an eligible named target. Clinic sizes have different case mixes.

The intended provider ranked first in 526 of 645 labelled cases. This includes 67 of 78 cases requiring review for unique initials or missing accents. Seven of the 78 lacked a matched chart and four degraded scans had no correct candidate. One external physician had a name similar to the signer, who appeared on the shortlist in all three renditions. All three stayed on hold without a selected recipient.

| Scan condition | Named targets confirmed | Chart type correct when expected | Correct mock filings | Incorrect mock filings |
| --- | --- | --- | --- | --- |
| Native | 183 / 189 | 173 / 205 | 47 / 54 | 0 |
| Regular fax | 146 / 189 | 173 / 205 | 42 / 54 | 0 |
| Degraded fax | 102 / 189 | 169 / 205 | 24 / 54 | 0 |
| All | 431 / 567 | 515 / 615 | 113 / 162 | 0 |

Of 49 missed eligible filings, 27 lacked a verified recipient list, including 20 without a confirmed chart. Other holds can overlap. The mock rejected all three stale submissions. Junk triage found 66 of 99 examples with no false junk flags. No wrong charts or wrong filings were observed. The clinic should validate its own roster and scan quality in shadow mode before considering unattended filing.

## Earlier development comparison with provider codes

The comparison uses 930 identical PDF digests and answer keys. The rules and model variants use the same decoded pages. Each run scores six fields, including the mock's final action. The description and subtype are shown for inspection and have no independent answer key.

| Mode | Correct chart type when expected | Correct eligible filings | Incorrect filings | All six fields correct | Junk found | False junk flags |
| --- | --- | --- | --- | --- | --- | --- |
| Previous baseline | 349 / 615 | 15 / 231 | 0 | 297 / 930 | 71 / 99 | 0 |
| Rules and image checks at `a8171f8fc414` | 439 / 615 | 158 / 231 | 0 | 549 / 930 | 63 / 99 | 0 |
| Single reading with E5 at `a8171f8fc414` | 513 / 615 | 130 / 231 | 0 | 572 / 930 | 66 / 99 | 0 |
| Rules with lab range check at `87cc90957d90` | 439 / 615 | 157 / 231 | 0 | 548 / 930 | 63 / 99 | 0 |
| E5 with selective second reading at `87cc90957d90` | 513 / 615 | 157 / 231 | 0 | 599 / 930 | 66 / 99 | 0 |

The [second reading](document-processing.md#when-a-report-gets-a-second-reading) resolved 30 of the 54 initial disagreements. Three confirmations still lacked a verified chart or recipient. The mock completed 27 additional correct filings across 14 distinct narratives. These included 14 consultation letters, five pathology reports, four imaging reports and four laboratory reports. The other 903 PDFs had unchanged scored outcomes compared with the single reading. All first choices stayed the same.

Of the 28 eligible PDFs previously held only for a model disagreement, one degraded laboratory fax remained on hold. The shared range check could not establish a separate observation from the extracted table. This also reduced the rules-only filing count by one. The current rules and hybrid runs completed the same number of filings. The hybrid run identified 74 additional expected chart types and three more junk faxes. It still held 74 eligible PDFs and missed 33 junk faxes.

| Hybrid result with second reading | Native text | Regular fax | Degraded fax |
| --- | --- | --- | --- |
| Correct chart type when expected | 173 / 205 | 172 / 205 | 168 / 205 |
| Correct eligible filings | 66 / 77 | 62 / 77 | 29 / 77 |
| Junk found | 23 / 33 | 22 / 33 | 21 / 33 |

Early triage bypassed the classifier for 178 PDFs. The remaining 752 received a model result. In a separate experiment the raw classifier saw all 930 PDFs, including the bypassed packets. Five patient faxes received a raw junk suggestion. The shared checks prevented these from being marked as junk. No packet was deleted.

These are development results on 310 narratives seen in three formats. No local patient records were used. Staff should use shadow review to check different senders and layouts, especially poor scans and long packets. The synthetic set does not establish performance for those populations.

## Previous development baseline

The full run of `ca-fax-1` at seed 42 and processing revision `7742331fef12` decoded all 1,101 pages. Of these, 734 required OCR. All 930 PDF digests were distinct. The 310 underlying cases repeat across the three scan conditions.

| Edition | Type correct when a chart type was expected | Junk detected | False junk flags | Correct mock filings | Incorrect mock filings |
| --- | --- | --- | --- | --- | --- |
| Native | 119 / 205 | 25 / 33 | 0 | 15 / 77 eligible | 0 |
| Regular fax | 118 / 205 | 24 / 33 | 0 | 0 / 77 eligible | 0 |
| Degraded fax | 112 / 205 | 22 / 33 | 0 | 0 / 77 eligible | 0 |
| All PDFs | 349 / 615 | 71 / 99 | 0 | 15 / 231 eligible | 0 |

The dashboard's overall type match was 615 of 930, including 266 correctly unclassified documents. The narrower type measure above excludes documents that should have no chart type. The mock retained 216 eligible PDFs. The date safeguard held every scan that depended on OCR for its date. The classifier also missed 28 unsolicited faxes. Keep staff review in place.

The previous development pass made five incorrect simulated filings. The revision required stronger evidence of a completed report, held unconfirmed OCR dates and expanded mail detection. In the 927 directly comparable PDFs, incorrect commits fell from five to zero while missed filings rose from 186 to 216. Three editions of a transmission failure notice were excluded from that comparison because its expected mail label was corrected to office correspondence. Both runs used identical document bytes.

## Corpus and realism

| Collection | Distinct cases | Representative material |
| --- | --- | --- |
| Laboratory and pathology | 30 | Haematology, chemistry, microbiology, cytology and surgical pathology |
| Diagnostic imaging | 28 | Radiography, ultrasound, CT, MRI, mammography and requisitions |
| Specialists | 30 | Consultation letters, advice, referral intake and returned requests |
| Hospital | 28 | Discharges, emergency visits, procedures and transfer notices |
| Community services | 30 | Home care, public health, immunization and photograph transmittals |
| Pharmacy | 26 | Renewal requests, medication reviews, substitution and coverage |
| Insurance, records and legal | 32 | Disability, workplace and motor claims, legal correspondence and chart transfers |
| Laboratory requests | 26 | Requisitions and specimen requests, separated from completed results |
| Unsolicited promotions | 32 | Sales, business offers, product demonstrations and sponsored invitations |
| Administrative | 30 | Wrong numbers, delivery notices, office moves, outages and schedules |
| Safety | 18 | Competing charts, missing IDs, inactive records, missing pages, mixed patients, conflicting dates, stale writes, duplicate submissions and lost responses |

The collection includes 250 English and 60 French cases across all ten provinces and three territories. The 32 promotional faxes and an extra safety case give 33 junk examples. The full run renders those as 99 PDFs. See the [original case definitions](../bench/corpus/safety.json) for the safety scenarios. The remaining collections in `bench/corpus` use the same format. Public Canadian blank forms and workflow references informed vocabulary, field choices and units. The accompanying `*.sources.txt` files and exported `references.txt` document those references. No patient chart was imported. A photograph case represents a transmittal sheet, with no human photograph.

Each PDF has a fax line, sender details, a fictional test marker and a page sequence. Patient documents use synthetic demographics and intentionally invalid health numbers. Examples include letters, checklists, longitudinal notes, continuation sheets, cover pages and SI-unit tables. Native pages contain selectable text. The two image-only editions simulate 204 × 196 and 204 × 98 dpi fax sampling, with thresholding, skew, line defects and speckle on the degraded copy. The generator uses PDF images, without a fax modem or a physical print-and-scan stage.

The harness invokes the [office pipeline](document-processing.md) for decoding, triage, page classification, identity extraction, chart matching and proposal checks. Only the adapter supplies fictional charts and routes. The mock checks the current revision, duplicate state, simulated owner, recipients and receipt. It can refuse stale work or lose the acknowledgement after committing.

The [answer key](../bench/cases.py) identifies defects in the incoming packet separately from the follow-up described in it. A missing page keeps intake open. A complete notice about a missing record or a future result can go straight to the provider. The key expects an unread assignment for eligible patient faxes with a unique active patient and verified route, including the patient’s MRP when needed. An uncertain date, heading or type can accompany an assignment as a document note. Unresolved additional copies or failed safety checks keep intake open. A stale submission gets no action or comment.

Use this corpus for development and regression testing. Local rules have been refined against it. Its results describe this test collection only. Staff still need to evaluate representative local cases under a separately authorized shadow workflow. No pass score, sample count or elapsed period grants assignment authority.

## Isolating the effect of inference

The AI run requires successful local inference whenever the pipeline calls the classifier, including second readings. Clear non-chart and conflicting packets can bypass it. The report records the model, selected page numbers, ranked purposes and decision basis per case. **Second readings** shows every recheck. **Confirmed on second reading** includes reports that still need staff for another reason. **Unresolved model disagreement** includes cases where another check prevented a second reading. **Skipped after triage** shows where the model was unnecessary.

Open **Inspect** to see the outline used by the second reading and a quoted line with its page number. Compare it with the linked PDF. The CSV includes the ranking, second suggestion, status, result page and quote. The summary separates confirmations from completed inbox assignments.

To compare the same OCR readings with and without a model, first capture the existing synthetic PDFs. The following example uses an environment with the pinned app, AI and benchmark packages, local Tesseract language data and the downloaded weights.

```sh
export MOAI_OCR_MODELS="$PWD/.models/ocr"
export MOAI_E5_MODELS="$PWD/.models/e5"
python -m bench.capture benchmark-runs/PRIOR_RUN/cases benchmark-runs/decoded
python -m bench --suite full --cases benchmark-runs/PRIOR_RUN/cases --decoded benchmark-runs/decoded --require-ai --compare <benchmark-runs/PRIOR_RUN/results.json >benchmark-runs/hybrid.zip
env -u MOAI_E5_MODELS -u MOAI_AI_SOCKET python -m bench --suite full --cases benchmark-runs/PRIOR_RUN/cases --decoded benchmark-runs/decoded >benchmark-runs/rules.zip
```

Use a new capture after changing OCR. Replay checks the PDF digest for every decoded record. Replay elapsed time excludes the earlier decoding stage. Each row carries its recorded decoding time. The synthetic directory and decisions are recreated for each pass. `python -m bench.infer benchmark-runs/decoded benchmark-runs/hints --jobs 1` runs the classifier alone on the excerpts, including bypassed mail. Those raw hints never become mock receipts.

### Repeat the Qwen comparison

Use a local copy of [Qwen3.5 0.8B Q4_K_M](https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF/tree/f36b1ea49a332ede8fe5f389bbf5b3575ef71f48) and a compatible CPU build of llama.cpp. The tested 579,615,840-byte GGUF has SHA-256 `fb044e93939a70469c905781334f5de1e6c8b608ced6cbc8c9249bd4127d9526`. Set `QWEN_GGUF` to its local path. The following shell example uses the synthetic captures above and an extracted E5 run with matching inputs. It leaves the office configuration unchanged.

```sh
(
  set -eu
  umask 077
  socket_dir=$(mktemp -d)
  export MOAI_AI_SOCKET="$socket_dir/model.sock" MOAI_AI_MODEL=qwen08
  unset MOAI_E5_MODELS
  llama-server -m "$QWEN_GGUF" --alias "$MOAI_AI_MODEL" --host "$MOAI_AI_SOCKET" \
    -ngl 0 -np 1 -c 2048 --reasoning off --no-webui --log-disable &
  server=$!
  trap 'kill "$server" 2>/dev/null || true' EXIT
  until curl -fsS --unix-socket "$MOAI_AI_SOCKET" http://localhost/health >/dev/null 2>&1
  do
    kill -0 "$server"
    sleep 1
  done
  python -m bench --suite full --jobs 1 --require-ai --compare \
    --cases benchmark-runs/PRIOR_RUN/cases --decoded benchmark-runs/decoded \
    <benchmark-runs/PRIOR_RUN/results.json >benchmark-runs/qwen08.zip
)
```

The [local chat adapter](../moai/inference.py) requests one JSON purpose with thinking disabled. The example uses one worker and calls the model for each eligible PDF. The comparison above shared identical inputs across renditions. Expect different run times. Check the model status and the number of paired PDFs before interpreting a difference.

## Testing an additional AI skill

For a smaller independent check of a category and date extractor, the [16 short classification cases](../examples/classification-cases.json) can run separately from the PDF benchmark.

```sh
docker compose run -T --rm --no-deps test python manage.py evaluate --inputs > inputs.jsonl
docker compose run -T --rm --no-deps test python manage.py evaluate --responses < responses.tsv
```

The first command emits only IDs and synthetic page text. An external test harness supplies one line per case, in order, with its ID, a tab and a [structured suggestion](../contracts/suggestion.schema.json). Each suggestion has a category and date. Unknowns use JSON null. Every supplied field needs a value, page number and verbatim quote. Additional keys, chart choices, tool actions, invented quotes, malformed dates and invalid pages are rejected. The test reports missing and wrong predictions separately. A quote can exist and still be misinterpreted.

The optional local chat classifier uses a Pydantic vocabulary and a constrained response. The separate category and date experiment has its own published JSON contract. Use the provider's structured output support and recheck evidence locally. Preserve the model, prompt and configuration revisions in the evaluation. Never pass the model credentials, chart directories, tool access or filing authority. Reuse the current tests and ledger for adjudication and recovery.
