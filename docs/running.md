<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Running the pilot

[Project guide](../README.md) · [Canadian benchmark](benchmark.md) · [Integration design](carlos.md)

Use a single Docker host and Docker Compose v2 with BuildKit. The application has one Python 3.13 and Django 5.2 image. Gunicorn serves the office UI. The separate worker claims jobs directly from the SQLite ledger. No Redis, Huey, PostgreSQL or SSO service is needed. The training installation and regular installation have separate project names and separate volumes.

## First run with fictional records

```sh
./scripts/demo
```

Choose a local supervisor username, optional email and a strong password. No preset credentials exist. Open `http://127.0.0.1:8080/`. Set `MOAI_PORT=8081` before the command to choose a different port. The first run creates six shadow cases, one case awaiting assisted review and one office check. Repeating the command keeps existing work. Use `./scripts/demo stop` to stop the services and keep the volume.

1. Open **Shadow review**. Compare a discrepancy with the original and record a finding. On a new case, staff record the outcome before MOAI reveals its proposal. Later observations preserve earlier evidence.
2. Use **Add document** to upload a synthetic PDF, JPEG, PNG or TIFF up to 25 MiB. Try [the synthetic report](../examples/synthetic-report.pdf). Even a byte-identical upload cannot become a trusted simulation. Archive only the local preview.
3. Check **Possible junk** for flagged uploads. Inspect the page evidence. Marketing signals mixed with patient details require review. A flag cannot route, discard or delete a fax. In shadow mode, record the actual mail class to expose a false flag even when both dispositions are held.
4. Choose **Use sample report** to simulate inbox assignment, then check the receipt in **Office checks**. Verify the unread destination and the absence of a chart attachment. A supervisor can choose **Enable unattended simulation** in Settings and add a new sample. The built-in sample is a radiology report. The same policy applies to all enabled patient types. Use the [mock benchmark](benchmark.md) to test other documents. Flag a correction to pause. Older approvals cannot cross a configuration change.
5. Open **Settings** to review the [nine CARLOS types](../defaults/carlos/document-types.json). Add local terms as literal comma-separated phrases. Guidance is descriptive. The rules use the phrases. Unclear documents stay unclassified. Junk and office mail have separate labels outside the chart taxonomy.

### Document type mapping

In **Settings → Document types**, check the active patient types against the clinic’s CARLOS catalogue. Use **Add type** to register a clinic type locally with its exact CARLOS value. This leaves CARLOS unchanged. The nine initial values match the Ontario and BC defaults.

In **Document type mapping**, choose a target for each recognized class. For instance, both diagnostic and imaging requisitions can use the same local orders type. A clinic can change one later without modifying the classifier.

- **Matching key or default** uses an enabled type with the class key, then **Default for unmatched classes**. The initial default is `others`.
- An explicit target takes precedence. **Leave unclassified** suppresses the mapping. A disabled explicit target also leaves the type blank until corrected. An unknown or mixed packet cannot use the default.
- Choose **Save mappings**. This pauses simulated assignments, invalidates pending approvals and applies to new analyses. Existing previews and batches keep their original settings. Recheck sample documents before resuming simulation.

### Preview multiple PDFs

Open **Worklist → Upload PDFs** on localhost or HTTPS. Choose **Documents only** for extraction and classification, or **Test with mock clinic** for fictional directory checks. Download the four examples from this page and select Maple Grove to try them. Use **Mixed benchmark clinics** for the [full image-only trial](benchmark.md#image-only-website-test).

Click a ready filename to inspect its pages in a new tab. **Skip** leaves the result unreviewed. **Agree** or **Flag issue** records local feedback. The staff member who started the batch can return through **My batches**, reselect missing originals, retry recoverable failures, or cancel one file or all remaining work. Cancelling preserves finished results. Archive makes reviews read-only. Batch previews have no live lookup, dispatch or promotion path.

Use `MOAI_BATCH_UPLOADS=0` to pause new uploads. Set `MOAI_BATCH_RETENTION_DAYS` before archiving to apply a site retention period. The default is no automatic expiry. See [storage and recovery](manual-batch-preview.md#5-operation).

### Provider copies

Use the verified addressee as the primary destination. When **Copy to** is the only named destination, that clinician is the addressee. An explicit CC alongside the addressee overrides the default copy policy. If the two names resolve to different clinicians, send one unread copy to the verified CC. If they resolve to the same clinician, deliver only once. Never add a third recipient.

Without a separate CC field, the default `MOAI_COPY_MRP=1` copies the patient’s verified most responsible provider (MRP) if different from the addressee. Deduplicate by provider number.

**MRP fallback** applies when the fax lacks a verified addressee, including an ambiguous name or spelling suggestion. Use only the uniquely matched patient’s active, authorized MRP. Conflicting instructions or an unresolved required copy still need staff.

Set `MOAI_COPY_MRP=0` at startup to disable the default copy. Explicit CCs and the MRP fallback remain in effect. Use the same value for the web and worker processes. In the training fixture, `A17` is the addressee and `Q04` is the additional clinician. The local office check creates no inbox copy. The connected app cannot write to CARLOS.

### Clinical holds

In the mock, the provider reviews the unread assignment. Verified delivery closes intake without a comment, including when the MRP is the sole destination. The preview shows uncertain document type, title or observation date as advisories. These alone require no extra staff review.

Urgent questions and amended reports follow the same provider route. **Checks → Urgent or abnormal** in the batch list shows detected signals, including cases with no safe delivery. Open the PDF to see the wording and whether the mock would set [the document flag](carlos.md#document-attention). Keep the clinic’s urgent-result procedures in place.

A request for a booking, callback, signature, records or a prescription goes to the clinician. The same applies to a notice that a result will follow. The provider decides on follow-up. MOAI takes no action on the request itself.

Use **Checks → Patient exceptions** to find processing problems. Missing pages, conflicting enclosures or unsafe recipient instructions keep intake open with one comment where safe. A verified provider can still receive an unread copy for review. An unresolved CC limits that delivery to the verified addressee. Delivery alone never clears a processing exception.

If the patient is unconfirmed, the required provider is unavailable or delivery is unsafe, escalate to staff. Do not substitute a clinic-wide covering clinician or office account. Office mail, junk and uncertain packets stay with staff. Preview, shadow and the connected CARLOS pilot do not deliver these items.

## Local inference

Use Python 3.11 or later on the setup host. The default Compose file works without model weights. To use the local models for the training clinic, run the following in the checkout. The demo script preserves the training project name and volume.

```sh
./scripts/get_models
MOAI_AI=1 ./scripts/demo
```

The setup script downloads about 134 MiB of verified model files to `.models/`. The isolated worker mounts the directory read-only. It runs the [document pipeline](document-processing.md) locally. No GPU, remote model account, database server or background browser session is required. The built-in trusted sample is reserved for testing simulated effects. Upload a fictional benchmark PDF in preview to exercise extraction, model inference and evidence review.

For a separate read-only CARLOS installation, include `-f compose.ai.yaml` alongside the other Compose files when starting the worker. The same model files also serve the benchmark through `compose.benchmark-ai.yaml`.

## Separate read-only installation

Use only an authorized test deployment with fictional records. Stop the demo first or use a different port. Keep `MOAI_DEMO` unset.

```sh
docker compose build web
docker compose run --rm --no-deps init
docker compose run --rm --no-deps init python manage.py createsuperuser
docker compose run --rm --no-deps init python manage.py add_reviewer reviewer1
docker compose up -d --no-build --wait web worker
docker compose ps
```

Staff passwords use Argon2. Each reviewer sees their own submissions. Supervisors can change classification settings and see local submissions. Even supervisors cannot read someone else's CARLOS document. Current CARLOS access and the document digest are checked again for detail and image requests. The worker and migration containers have no network. The web port binds to loopback.

The optional CARLOS configuration is a JSON file outside the checkout. Give the container user (UID 10001) read access and restrict host access. Use a separate deployment and volume for every site. The keys under `readers` are local Django account IDs represented as strings. To list them, run the following in the regular installation.

```sh
docker compose run --rm --no-deps init python manage.py shell -c 'from django.contrib.auth import get_user_model; print(list(get_user_model().objects.values_list("pk","username")))'
```

Use the [CARLOS OAuth instructions](carlos.md) to provision individual read-only grants. The following example uses placeholders.

```json
{
  "base": "https://carlos.example.invalid/carlos",
  "consumer": "consumer-key",
  "consumer_secret": "consumer-secret",
  "worklists": false,
  "directory": false,
  "providerRoster": {"Q04": [], "A17": ["Kate Patel"]},
  "readers": {
    "1": {"provider": "Q04", "token": "user-token", "token_secret": "user-secret"}
  }
}
```

```sh
export MOAI_CARLOS_FILE=/absolute/protected/carlos-read.json
docker compose -f compose.yaml -f compose.carlos.yaml up -d --no-build --wait web worker
```

Only the web service receives the file. The adapter checks the expected provider using `GET /oauth/info` and reads an authorized stored ID with `GET /document/{id}/content` beneath the deployment's `/ws/services` root. A site with the proposed worklist extension may explicitly set `worklists` to true for the catalog and exact stored-item readback. The optional [assigned-state readback](carlos-driver.md#2-beta-11-mappings) can supply inbox evidence for a stored document. Current chart metadata alone cannot verify unread assignment or establish its timing. Staff can always record an independently observed outcome locally.

Before enabling provider matching, set `providerRoster` to the clinic-approved CARLOS provider numbers, each mapped to a list of approved full-name aliases. Include authorized recipients and any clinicians who may receive a copy. Use an empty list when a doctor has no aliases. In the example, only Q04 and A17 are eligible, and the clinic has verified that Kate Patel is an alias for A17. Replace all example values. Keep this file protected and review it when providers join, leave or change names. Never put a billing number or an initial in the alias list.

Leaving the map empty or absent keeps recipients unverified. A missing configured account, a malformed response or a duplicate provider number prevents the lookup from completing. Check that the approved accounts are still active and visible to the reader before retrying.

Setting `directory` to true enables the optional chart and provider check for an imported patient document that meets the [identity rules](document-processing.md#how-moai-identifies-the-patient). It requires the individual reader's `demographic.read` and `provider.read` permissions. The importing staff member chooses **Check directory** or **Finish without lookup**. The web service reauthorizes the stored original and verifies its digest. Each search covers both active and inactive results. The adapter reads current details and checks the named recipient against the approved clinic roster. A failed lookup leaves the decision pending. Finishing without a lookup keeps the document on hold. The final proposal is sealed once and shadow results remain hidden until staff record the outcome.

The optional [Playwright reader](../moai/adapters/stored_view.py) covers missing type-list and filing-detail paths. An integration must provision an isolated authorized page separately. The default app never opens a browser or watches a staff session. API errors, access denial and ambiguous pages stop the operation.

## Scope and storage

The pilot handles manual input, local suggestions, read-only directory checks, original page review, per-case shadow evidence and simulated inbox assignment. The benchmark exercises fictional chart matching in isolation. The office app cannot sweep native queues, import charts, register patients, create follow-ups or write to CARLOS. The design documents cover these future workflows, the broader module registry and additional storage providers. No remote inference is configured.

Each installation stores its SQLite ledger, session signing key and protected document vault together in the local `/data` volume. Do not share a volume between deployments or place it on a network drive. Stop web and worker before copying the complete volume for an offline backup. The example Compose files provide no disk encryption or external TLS endpoint. Before any clinical use, validate the integration and access model, configure encrypted storage and backups, test restore and retention, and complete the clinic's privacy and operational review. Only set `MOAI_HTTPS=1` behind a trusted HTTPS proxy that overwrites the forwarded protocol header. Set `MOAI_HOSTS` to the permitted host names.

## Automated checks

```sh
docker compose build web
docker compose run --rm --no-deps test
docker compose run --rm --no-deps test python manage.py evaluate
docker compose -f compose.benchmark.yaml build
docker compose -f compose.benchmark.yaml run --rm --no-deps benchmark python -m unittest bench.test_benchmark
```

The test service uses a separate temporary directory. For optional UI checks, install Python Playwright and Chromium on the test host. Use a disposable training project because the browser test changes simulator settings and adds local cases. The script prompts for the test login. Set `MOAI_BENCHMARK_RUN` to an extracted quick, native or full benchmark directory to include a junk fax and a simulated false flag. Set `CHROMIUM` to the browser executable if using system Chromium.

```sh
MOAI_DEMO_PROJECT=moai-browser-test ./scripts/demo
python scripts/check_stored_view.py
python scripts/browser_test.py
MOAI_DEMO_PROJECT=moai-browser-test ./scripts/demo stop
```

The application image uses a pinned Python base, hashed wheels and verified OCR files. The benchmark image adds ReportLab. When only a Linux x86-64 host can fetch packages, run `./scripts/cache_packages` on the host first. A complete local cache can then be used during the build. The base image must also be available.
