# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Extract short, verbatim purpose cues for the local classifier."""

import re
from functools import lru_cache

from . import labels
from .mail import fold

# Headings establish what the document is doing. A clinical term by itself
# (such as a test named in a referral) gives much less context.
SECTIONS = (
    "clinical question",
    "specialist response",
    "history",
    "examination",
    "assessment",
    "opinion",
    "plan",
    "advice",
    "recommendations",
    "follow-up",
    "indication",
    "technique",
    "comparison",
    "findings",
    "impression",
    "conclusion",
    "diagnosis",
    "specimen",
    "gross description",
    "microscopy",
    "results",
    "interpretation",
    "test result",
    "analyte",
    "reference range",
    "comments",
    "disposition",
    "motif",
    "avis",
    "recommandations",
    "suivi",
    "examen",
    "évaluation",
    "comparaison",
    "résultats",
    "analyse",
    "diagnostic",
    "interprétation",
    "commentaire",
)
ACTIONS = (
    "requested",
    "request",
    "requisition",
    "referral",
    "appointment",
    "renewal",
    "order",
    "prescription",
    "discharge",
    "pending",
    "final report",
    "not performed",
    "cancelled",
    "demande",
    "requête",
    "renouvellement",
    "rendez-vous",
    "congé",
    "en attente",
    "annulé",
)
NOISE = re.compile(
    r"^(?:confidential|confidentiel|if (?:you|this)|this transmission|ce message|"
    r"electronically|end of (?:report|transmission)|fin du rapport|www\.|https?://)\b"
)


@lru_cache(maxsize=1)
def _tools():
    from spacy.pipeline import Sentencizer

    return Sentencizer(), labels.phrases({"section": SECTIONS, "action": ACTIONS})


def select(lines, header_end, budget=180):
    """Retain headings and complete statements without changing their words or polarity."""
    segment, matcher = _tools()
    # The last heading lines before the patient panel usually identify the
    # specialty and report. Avoid filling the model window with the letterhead.
    end = header_end or 2
    header = [s for s in lines[max(0, end - 3) : end] if not NOISE.search(fold(s))]
    sections, actions, body = [], [], []
    passages = []
    for line in lines[end : end + 60]:
        if (
            passages
            and not passages[-1].endswith((".", "?", "!", ":"))
            and (
                line[0].islower()
                or passages[-1].casefold().split()[-1] in {"no", "not", "ne", "sans", "pas"}
            )
        ):
            passages[-1] += " " + line
        else:
            passages.append(line)
    for line in passages:
        if NOISE.search(fold(line)):
            continue
        doc = segment(labels.tokenizer().make_doc(line))
        for sentence in doc.sents:
            text = sentence.text.strip()
            hits = matcher(sentence)
            if len(sentence) <= 7 and hits and not text.endswith((".", "?", "!")):
                sections.append(text)
            elif hits and text.endswith((".", "?", "!")):
                actions.append(text)
            elif len(sentence) > 1:
                body.append(text)
    chosen = []
    for phrase in dict.fromkeys(header + sections + actions + body):
        if len(phrase) <= budget:
            chosen.append(phrase)
            budget -= len(phrase) + 1
    return "\n".join(chosen)
