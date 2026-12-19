# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""The evaluation service only records local evidence and never dispatches actions."""

from collections import Counter

from .workflow import ACTIONS, compare


def results(docs, view="all"):
    totals = Counter()
    rows = []
    for doc in docs:
        obs = next(iter(doc.observations.all()), None)
        if not hasattr(doc, "prediction"):
            status, lines = "Not evaluated", []
        else:
            status, lines = compare(doc, obs)
        finding = next(iter(obs.reviews.all()), None) if obs else None
        diffs = [key for key, _, _, value in lines if value == "Different"]
        key = {
            "Agreement": "match",
            "Discrepancy": "diff",
            "Awaiting outcome": "waiting",
            "Incomplete": "partial",
            "Not evaluated": "pending",
        }[status]
        totals["total"] += 1
        totals[key] += 1
        if finding:
            totals["reviewed"] += 1
        proposal = None
        if obs and hasattr(doc, "prediction"):
            action = doc.prediction.fields["action"]
            totals[action] += 1
            proposal = ACTIONS.get(action)
        if view in ("all", key) or (view == "open" and obs and not finding):
            rows.append(
                {
                    "doc": doc,
                    "observation": obs,
                    "proposal": proposal,
                    "actual": ACTIONS.get(obs.fields.get("action")) if obs else None,
                    "finding": finding,
                    "status": status,
                    "key": key,
                    "diffs": diffs,
                }
            )
    totals["comparable"] = totals["match"] + totals["diff"]
    return rows, dict(totals)
