# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Bootstrap schema v3 inside the same transaction as application metadata."""
import json
import sqlite3
import uuid
from django.conf import settings
from django.db import migrations


def install(apps, editor):
    if editor.connection.vendor != "sqlite" or sqlite3.sqlite_version_info < (3,42):
        raise RuntimeError("MOAI requires SQLite 3.42 or newer")
    # Let Django own the connection pragmas and the outer transaction.
    statement = ""
    for line in (settings.ROOT/"contracts/ledger.sql").read_text().splitlines():
        if line.strip().startswith(("--","PRAGMA ","BEGIN IMMEDIATE","COMMIT")):
            continue
        statement += line+"\n"
        if sqlite3.complete_statement(statement):
            editor.execute(statement)
            statement = ""
    if statement.strip():
        raise RuntimeError("Incomplete ledger DDL")
    editor.execute("CREATE UNIQUE INDEX local_work ON work(work_id)")
    editor.execute("PRAGMA user_version=3")
    for table in ("moai_prediction","moai_observation","moai_review","moai_simulatedeffect"):
        for command in ("UPDATE","DELETE"):
            editor.execute(f"""CREATE TRIGGER {table}_no_{command} BEFORE {command} ON {table}
                            BEGIN SELECT RAISE(ABORT,'immutable evidence'); END""")
    editor.execute("""CREATE TRIGGER frozen_request BEFORE UPDATE ON moai_filing
                  WHEN OLD.receipt IS NOT NULL OR OLD.plan != NEW.plan OR OLD.id != NEW.id
                  OR OLD.document_id != NEW.document_id OR OLD.reviewer_id IS NOT NEW.reviewer_id
                  BEGIN SELECT RAISE(ABORT,'immutable request'); END""")
    apps.get_model("moai","Binding").objects.create(
        scope_id=uuid.uuid4().bytes,site_id=uuid.uuid4().bytes,deployment_id=uuid.uuid4().bytes,
        adapter_key="simulator" if settings.DEMO else "carlos")
    defaults = json.loads((settings.ROOT/"defaults/carlos/document-types.json").read_text())
    model = apps.get_model("moai","Category")
    for key,spec in defaults.items():
        model.objects.create(key=key,native=spec["type"],label=spec["label"],guidance=spec["guidance"])


class Migration(migrations.Migration):
    dependencies=[("moai","0001_initial")]
    operations=[migrations.RunPython(install)]
