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
3. Check **Possible junk** for flagged uploads. Inspect the page evidence. Marketing signals mixed with patient details require review. A flag cannot file, discard or delete a fax. In shadow mode, record the actual mail class to expose a false flag even when both dispositions are held.
4. Choose **Use sample report** to simulate assisted filing, then check the receipt in **Office checks**. A supervisor can turn on **Enable unattended simulation** in Settings and add a new unattended radiology sample. Flag a correction to pause. Older approvals cannot cross a configuration change.
5. Open **Settings** to review the [nine CARLOS types](../defaults/carlos/document-types.json). Add local terms as literal comma-separated phrases. Guidance is descriptive. The rules use the phrases. Unclear documents stay unclassified. Junk and office mail have separate labels outside the chart taxonomy.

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
  "readers": {
    "1": {"provider": "Q04", "token": "user-token", "token_secret": "user-secret"}
  }
}
```

```sh
export MOAI_CARLOS_FILE=/absolute/protected/carlos-read.json
docker compose -f compose.yaml -f compose.carlos.yaml up -d --no-build --wait web worker
```

Only the web service receives the file. The adapter checks the expected provider using `GET /oauth/info` and reads an authorized stored ID with `GET /document/{id}/content` beneath the deployment's `/ws/services` root. A site with the proposed worklist extension may explicitly set `worklists` to true for the catalog and exact stored-item readback. Current readback leaves filing chronology unknown. Staff can always record an independently observed outcome locally.

The optional [Playwright reader](../moai/adapters/stored_view.py) covers missing type-list and filing-detail paths. An integration must provision an isolated authorized page separately. The default app never opens a browser or watches a staff session. API errors, access denial and ambiguous pages stop the operation.

## Scope and storage

The pilot handles manual input, rule-based suggestions, original page review, per-case shadow evidence and simulated filing. The benchmark exercises fictional chart matching in isolation. The office app cannot match real patients, sweep native queues, import charts, register patients, create follow-ups or write to CARLOS. The design documents cover these future workflows, the broader module registry and additional storage providers. No language model or external telemetry is enabled.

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
