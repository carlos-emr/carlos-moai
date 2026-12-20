# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Measure the first model suggestion as the first report moves through a long packet."""

import argparse
import hashlib
import json
import os
from collections import Counter
from itertools import product
from pathlib import Path
from unittest.mock import patch

from moai import inference
from moai.mail import fold

from .cases import expected, generate

PACKET_TEXT = {
    "en": {
        "cover": "Confidential fax\nFor the intended recipient only.",
        "open": [
            "Enclosure\nPlease see attached.\nFor your records.",
            "Correspondence\nContinued\nThe following material accompanies this transmission.",
        ],
        "after": [
            "Staff directory\nOffice telephone hours\nReception is open Monday through Friday.\nContact the switchboard for service extension numbers.",
            "Privacy information\nThis transmission is for the intended recipient only.\nPlease destroy any misdirected copies.",
            "Copy services\nContact records management to request additional copies.\nAllow ten business days for processing.",
            "Public transit\nThe municipal bus stops near the main entrance.\nAccessible parking is available.",
        ],
    },
    "fr": {
        "cover": "Télécopie confidentielle\nPour le destinataire désigné seulement.",
        "open": [
            "Pièce jointe\nVeuillez consulter le document ci-joint.\nPour vos dossiers.",
            "Correspondance\nSuite\nLes documents suivants accompagnent cet envoi.",
        ],
        "after": [
            "Répertoire du personnel\nHeures du bureau\nLa réception est ouverte du lundi au vendredi.\nContactez le standard pour les numéros de poste.",
            "Confidentialité\nCe message est réservé au destinataire désigné.\nVeuillez détruire les copies reçues par erreur.",
            "Service des archives\nContactez le bureau pour demander des copies supplémentaires.\nPrévoyez dix jours ouvrables pour le traitement.",
            "Transport collectif\nLe bus municipal dessert l’entrée principale.\nDes places de stationnement accessibles sont disponibles.",
        ],
    },
}


def cohort(root):
    groups = {}
    for key, record, _ in generate("native", 42, 1):
        if expected(record)["action"] != "Assign" or record["id"].startswith("safe"):
            continue
        pages = json.loads((root / (key + ".json")).read_text())
        body = [p for p in pages if not inference.COVER.search(fold(p["text"][:1000]))]
        if len(body) == 1 and body[0]["method"] == "Text":
            groups.setdefault((record["category"], record["language"]), []).append((key, body[0]))
    for kind in ("lab", "consult", "radiology", "pathology"):
        for lang, count in [("en", 6), ("fr", 2)]:
            group = sorted(
                groups[kind, lang], key=lambda row: hashlib.sha256(row[0].encode()).hexdigest()
            )
            if len(group) < count:
                raise ValueError("Run the full synthetic suite at seed 42 first")
            for key, page in group[:count]:
                yield key, kind, lang, page


def measure(root):
    model = inference.configured()
    if not model or not os.getenv("MOAI_E5_MODELS"):
        raise ValueError("Set MOAI_E5_MODELS for the local model")
    examples = list(cohort(root))
    for focused, cap in product(("0", "1", "auto"), ("1", "2", "3")):
        stats = Counter()
        with patch.dict(os.environ, MOAI_FOCUSED_EXCERPTS=focused, MOAI_EXCERPT_PAGES=cap):
            for index, (_, kind, lang, report) in enumerate(examples):
                text = PACKET_TEXT[lang]
                for before in range(3):
                    intro = ([text["cover"]] if index % 2 else []) + text["open"][:before]
                    packet = [dict(text=t, method="Text") for t in intro]
                    packet.append(report)
                    packet.extend(dict(text=t, method="Text") for t in text["after"])
                    reading = inference.predict(packet, model)
                    if reading["status"] != "ok":
                        raise RuntimeError("Incomplete classifier run")
                    stats["packets"] += 1
                    stats["correct"] += int(reading["purpose"] == kind)
                    stats["report_seen"] += int(len(intro) + 1 in reading["pages"])
                    stats["trailing_seen"] += int(max(reading["pages"]) > len(intro) + 1)
        yield dict(mode=focused, page_cap=int(cap), **stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="Extracted full synthetic benchmark")
    print(json.dumps(list(measure(parser.parse_args().run / "text")), indent=2))
