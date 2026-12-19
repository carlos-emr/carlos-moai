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
MOAI_AI=1 MOAI_COPY_MRP=0 ./scripts/benchmark --suite full --jobs 4
```

The script writes a fresh directory under `benchmark-runs/`. Open its `index.html` locally. When the host lacks `unzip`, extract `report.zip` first. Keep the case and text folders beside the HTML. The report works offline. It contains only synthetic documents and the run's results. A first build needs the application dependencies, OCR files and ReportLab. The [build cache](running.md) also supports the benchmark.

| Suite | Default PDF count | Purpose |
| --- | --- | --- |
| `quick` | 28 | All 18 safety scenarios as native PDFs plus one case from every other collection |
| `native` | 310 | One text PDF per case to isolate classification from OCR |
| `standard` | 310 | One deterministic mix of native, regular and degraded faxes, including every case |
| `full` | 930 | All three renditions of every case with identical clinical content |

The default seed is 42. Use `--seed 12` to change fictional dates, identities, fax lines and noise. Use `--copies 2` to exercise two variants per source in the same run. Variants share the same underlying clinical narrative. Parallelism defaults to three workers. Select one through four with `--jobs`. Use the same host and worker count for timing comparisons.

To compare a change with a prior run, pass its extracted `results.json` on standard input.

```sh
./scripts/benchmark --suite full --compare < benchmark-runs/PRIOR_RUN/results.json
```

For a browser and file integrity check on the extracted results, run `python scripts/check_benchmark.py benchmark-runs/PRIOR_RUN` with Python Playwright and Chromium. This checks every PDF digest, page count and extraction method plus the review filters and responsive layout.

The benchmark pairs only rows whose case ID, PDF digest, roster digest, patient directory digest and answer key all match. It marks fixed cases, regressions, changed differences and unchanged results. Edited documents and incompatible answer keys are unpaired. Changing the seed can leave no common cases. An empty comparison stops with an error.

## Provider inbox assignments

The current suite, `ca-fax-4`, verifies **unread delivery**. A chart reference is patient-matching evidence only. A successful assignment moves the original out of administrative intake and into the designated provider’s inbox. A verified second clinician can receive one unread copy. The mock checks delivery independently of the proposed plan and requires an intact original, no chart links and no acknowledgement. The scored primary provider must match even if the unordered recipient set is correct.

A single “Copy to” field names the destination on many reports. When the document explicitly addresses one clinician and copies another, the verified CC takes precedence. If there is no separate CC, the default copies a different verified most responsible provider (MRP). Set `MOAI_COPY_MRP=0` to turn off that default. A repeated name yields one item. Conflicting or unverified destinations keep the entire document in intake for review.

### Full mock run

Both runs used the same 930 synthetic PDFs and digest-verified captures of 1,101 pages, seed 42, with local E5 inference. The benchmark expected 267 eligible assignments. The mock completed 161 correctly and retained 106 further eligible documents for review.

| Automatic MRP copy | Primary assignments | Unread copies | Total unread deliveries | Incorrect assignments | Chart writes | Acknowledgements |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| On | 161 | 161 | 322 | 0 | 0 | 0 |
| Off | 161 | 0 | 161 | 0 | 0 | 0 |

All 161 assigned cases happened to have different named and responsible providers. Separate tests cover explicit CCs, duplicate destinations and missing or ambiguous copies. Each run left 769 documents in intake, commented once on 766 and left three changed items untouched. No assigned item received a comment. These are simulated results on 310 narratives in three formats. They do not establish clinical performance or enable live CARLOS writes.

## Review the results

1. Start with **Incorrect mock assignment**. Open the PDF, then use **Inspect** to compare the expected and observed patient match, type, date, primary provider, copies and disposition. Check whether MOAI proposed an assignment that the mock refused.
2. Switch to **Missed assignment** to see the work that would still need staff. Look at missed junk and false junk flags separately. A retained document may still have the wrong classification.
3. Use **Expected patient type** to examine each type, including unclassified patient faxes. The patient table groups by the expected type so a classification error stays visible in its original group. Compare scan quality, type, mail class, language, collection and jurisdiction. Read the extracted text when the date, patient panel or a checkbox was misread. Both blank values count as agreement for that field.
4. Use `results.csv` for individual decisions, `confusion.csv` for expected versus observed counts, `summary.json` for totals and latency, and `results.json` for comparisons. The archive also contains every PDF, page text, extraction methods and public reference notes.

Junk recall is the share of expected junk detected. Junk precision is the share of flagged faxes that were junk. An incorrect mock assignment is a simulated delivery with a difference in any scored field. A missed assignment is an eligible submission retained for review. The report distinguishes the proposed action from the mock's final decision. Timings include decoding, OCR and decision processing and exclude PDF generation. Concurrent load affects them. Cases have intentionally uneven distributions. A high rate of holds can reduce incorrect assignments and increase missed work.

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
- Did the intended physician appear in the shortlist or rank first? This includes a separate group of unique initials and missing accents that must stay in review. Shared initials, absent names and external physicians have no unique candidate in the key.
- Was the complete filing correct? This requires the responsible provider alongside the intended addressee and agreement on the remaining scored fields. A correct match alone cannot release a document.

The PDFs and eligibility criteria changed with each corpus version. Generate fresh PDFs and capture fresh OCR when moving between versions. Earlier results below use a different answer key.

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

The harness invokes the [office pipeline](document-processing.md) for decoding, triage, page classification, identity extraction, chart matching and proposal checks. Only the adapter supplies fictional charts and routes. The mock checks the current revision, duplicate state, simulated owner, recipients and receipt. It can refuse stale work or lose the acknowledgement after committing. The answer key is derived separately from the case annotations. It includes all enabled document types with a date, a unique active patient and verified routing unless marked for review. A real clinic can choose a different policy. The current test policy holds uncorroborated OCR dates, so image-only editions can show missed assignments by design.

Use this corpus for development and regression testing. Local rules have been refined against it. Its results describe this test collection only. Staff still need to evaluate representative local cases under a separately authorized shadow workflow. No pass score, sample count or elapsed period grants assignment authority.

## Isolating the effect of inference

The AI run requires successful local inference whenever the pipeline calls the classifier, including second readings. Clear non-chart and conflicting packets can bypass it. The report records the model, selected page numbers, ranked purposes and decision basis per case. **Second readings** shows every recheck. **Confirmed on second reading** includes reports that still need staff for another reason. **Unresolved model disagreement** includes cases where another check prevented a second reading. **Skipped after triage** shows where the model was unnecessary.

Open **Inspect** to see the outline used by the second reading and a quoted line with its page number. Compare it with the linked PDF. The CSV includes the ranking, second suggestion, status, result page and quote. The summary separates confirmations from actual mock filings.

To compare the same OCR readings with and without a model, first capture the existing synthetic PDFs. The following example uses an environment with the pinned app, AI and benchmark packages, local Tesseract language data and the downloaded weights.

```sh
export MOAI_OCR_MODELS="$PWD/.models/ocr"
export MOAI_E5_MODELS="$PWD/.models/e5"
python -m bench.capture benchmark-runs/PRIOR_RUN/cases benchmark-runs/decoded
python -m bench --suite full --cases benchmark-runs/PRIOR_RUN/cases --decoded benchmark-runs/decoded --require-ai --compare <benchmark-runs/PRIOR_RUN/results.json >benchmark-runs/hybrid.zip
env -u MOAI_E5_MODELS -u MOAI_AI_SOCKET python -m bench --suite full --cases benchmark-runs/PRIOR_RUN/cases --decoded benchmark-runs/decoded >benchmark-runs/rules.zip
```

Use a new capture after changing OCR. Replay checks the PDF digest for every decoded record. Replay elapsed time excludes the earlier decoding stage. Each row carries its recorded decoding time. The synthetic directory and decisions are recreated for each pass. `python -m bench.infer benchmark-runs/decoded benchmark-runs/hints --jobs 1` runs the classifier alone on the excerpts, including bypassed mail. Those raw hints never become mock receipts.

## Testing an additional AI skill

For a smaller independent check of a category and date extractor, the [16 short classification cases](../examples/classification-cases.json) can run separately from the PDF benchmark.

```sh
docker compose run -T --rm --no-deps test python manage.py evaluate --inputs > inputs.jsonl
docker compose run -T --rm --no-deps test python manage.py evaluate --responses < responses.tsv
```

The first command emits only IDs and synthetic page text. An external test harness supplies one line per case, in order, with its ID, a tab and a [structured suggestion](../contracts/suggestion.schema.json). Each suggestion has a category and date. Unknowns use JSON null. Every supplied field needs a value, page number and verbatim quote. Additional keys, chart choices, tool actions, invented quotes, malformed dates and invalid pages are rejected. The test reports missing and wrong predictions separately. A quote can exist and still be misinterpreted.

The optional local chat classifier uses a Pydantic vocabulary and a constrained response. The separate category and date experiment has its own published JSON contract. Use the provider's structured output support and recheck evidence locally. Preserve the model, prompt and configuration revisions in the evaluation. Never pass the model credentials, chart directories, tool access or filing authority. Reuse the current tests and ledger for adjudication and recovery.
