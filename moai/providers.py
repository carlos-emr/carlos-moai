# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Local clinician evidence. Only explicit, unique, exact destinations can be selected."""

import re
import unicodedata
from functools import lru_cache

from rapidfuzz import fuzz
from rapidfuzz.distance import DamerauLevenshtein

from . import fax_checks
from . import labels as nlp

LABELS = {
    "copy": ("copy to", "copyto", "copie à", "copie a", "copieà", "copié à", "cc"),
    "recipient": ("recipient", "destinataire", "to", "attention", "attn"),
    "ordering": ("ordering physician", "ordered by", "médecin prescripteur", "prescripteur"),
    "referring": ("referring physician", "referred by", "médecin référent"),
    "author": ("author", "auteur", "dictated by", "reported by", "dicté par"),
    "sender": ("sender", "from", "expéditeur"),
    "signer": (
        "signed by",
        "electronically signed by",
        "signé par",
        "transmission électronique par",
    ),
}
# A labelled column can follow a versioned health number or a BC PHN.
PANEL_END = re.compile(r"(?:\d[ .|’‘'·]*[A-Za-z]{2}|\b9\d{3}[ -]?\d{3}[ -]?\d{3})[ .|’‘'·]*$")
DESTINATIONS = {"copy", "recipient"}
UNRESOLVED = {"continuation", "possible copy"}
TITLE = re.compile(r"^(?:dr|dre|docteur|docteure)(?:[.,:]+\s*|\s+)", re.I)
DEGREE = re.compile(r",?\s+m\.?d\.?$", re.I)


@lru_cache(maxsize=1)
def _patterns():
    return nlp.phrases(LABELS)


def mentions(text, page):
    """Find labelled roles, including multiple fields on a single OCR line."""
    matcher = _patterns()
    follows_destination = False
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        if follows_destination and TITLE.match(re.sub(r"^(?:and|et|&)\s+", "", line, flags=re.I)):
            # A second physician on a wrapped line is a conflict, never a new route.
            yield {"page": page, "role": "continuation", "text": line[:120]}
        labels = nlp.fields(line, matcher)
        fields = []
        for label in labels:
            before, after = line[: label.start_char].strip(), line[label.end_char :]
            if label.text.casefold() in {"from", "to", "attention", "attn"} and (
                (before and not before.endswith("|") and not PANEL_END.search(before))
                or not after.lstrip().startswith(":")
            ):
                continue
            if (
                label.label_ in DESTINATIONS
                and before
                and not (before.endswith("|") or PANEL_END.search(before))
            ):
                # Avoid treating instructions, measurements or prose as a
                # routing field ("do not copy to ...", "10 cc", etc.).
                continue
            fields.append(label)
        follows_destination = bool(fields and fields[-1].label_ in DESTINATIONS)
        for i, field in enumerate(fields):
            stop = fields[i + 1].start_char if i + 1 < len(fields) else len(line)
            value = line[field.end_char : stop].strip(" :|")
            # Never let a long, truncated field become an exact match.
            yield {"page": page, "role": field.label_, "text": value if len(value) <= 120 else ""}


def _routing_text(data):
    """Only an optically verified row label may lose its apparent CC role."""
    text = data["text"]
    row = data.get("tableLabel")
    if row and data.get("method") == "OCR" and text.count(row) == 1:
        table = fax_checks.TABLE.search(text)
        if (
            table
            and table[1] == row
            and row.startswith("Cc ")
            and not TITLE.match(row[3:])
            and not row[3:].istitle()
            and row[3:].replace(" ", "").replace("-", "").isalpha()
        ):
            return text[: table.start(1)] + "C" + text[table.start(1) + 2 :]
    return text


def extract(pages, cover, checks=None):
    """A physician on the cover can contradict, but never supply, a route."""
    evidence = []
    for page, data in enumerate(pages, 1):
        is_cover = cover(data["text"])
        # A second glyph mistaken for another letter can only block, never
        # establish, a destination. Keep the original text for the reviewer.
        if data.get("method") == "OCR" and data.get("possibleCopy"):
            evidence.append(dict(page=page, role="possible copy", text=""))
            if checks is not None:
                checks.append(
                    dict(
                        page=page,
                        field="Table label",
                        text="Check a possible CC",
                        method="OCR and column layout",
                    )
                )
        routing = _routing_text(data)
        if routing != data["text"] and checks is not None:
            checks.append(
                dict(
                    page=page,
                    field="Table label",
                    text="Row C in an A/B/C table",
                    method="OCR and column layout",
                )
            )
        for field in mentions(routing, page):
            if is_cover and field["role"] != "continuation":
                if field["role"] not in DESTINATIONS or not TITLE.match(field["text"]):
                    continue
                field["role"] = "cover recipient"
            crop = data.get("copyName", {})
            if (
                data.get("method") == "OCR"
                and field["role"] == "copy"
                and field["text"] == crop.get("original")
            ):
                field["readings"] = crop.get("readings", [])
            evidence.append(field)
    return evidence


def normalized_name(text):
    value = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    value = DEGREE.sub("", TITLE.sub("", value.lstrip(". ’")))
    if value.count(",") == 1:
        family, given = value.split(",")
        if given.strip() and family.strip():
            value = given.strip() + " " + family.strip()
    return value.replace("’", "'")


def full_name(name):
    parts = name.split()
    return len(parts) >= 2 and all(
        re.fullmatch(r"[^\W\d_]+(?:[-'][^\W\d_]+)*", part) and len(part) > 1 for part in parts
    )


def _fold(name):
    # For ranking only. Accents and punctuation remain meaningful in exact comparisons.
    return "".join(c for c in unicodedata.normalize("NFD", name) if c.isalpha() or c == " ")


def collision_key(value):
    return _fold(normalized_name(value)).replace(" ", "")


def _rank(value, query, person):
    number = person["providerNo"]
    name = person["firstName"] + " " + person["lastName"]
    forms = [normalized_name(name), *(normalized_name(a) for a in person.get("aliases", []))]
    if value == number and any(c.isdigit() for c in number):
        return "code", 100
    key = _fold(query).replace(" ", "")
    if key and key in person.get("collisions", ()):
        return "homonym", 100
    if query in forms and full_name(query):
        return ("name" if query == forms[0] else "alias"), 100
    near = _fold(query)
    if not near.strip():
        return None
    # Keep abbreviated forms distinct from full-name matches, even when unique.
    family = _fold(normalized_name(person["lastName"]))
    scores = []
    for form in forms:
        spelling = _fold(form)
        if not spelling:
            continue
        if key == spelling.replace(" ", ""):
            return "similarity", 100
        if near in (family, spelling[0] + " " + family):
            return "abbreviation", 100
        if (
            near.split()[-1] == spelling.split()[-1]
            or DamerauLevenshtein.distance(near, spelling, score_cutoff=2) <= 2
        ):
            scores.append(fuzz.ratio(near, spelling))
    if scores:
        return "similarity", round(max(scores), 1)
    return None


def _destinations(evidence):
    """Return the addressee and optional labelled copy, or None on conflicting evidence."""
    recipients = {m["text"] for m in evidence if m["role"] == "recipient"}
    copies = {m["text"] for m in evidence if m["role"] == "copy"}
    covers = {m["text"] for m in evidence if m["role"] == "cover recipient"}
    if any(m["role"] in UNRESOLVED for m in evidence):
        return None
    if len(recipients) > 1 or len(copies) > 1 or len(covers) > 1:
        return None
    # One cover alone cannot authorize a route. A conflict still needs staff,
    # even when there is no addressee in the body of the document.
    if (recipients or copies) and covers - (recipients or copies):
        return None
    return (*recipients, *copies)


def has_destination(evidence):
    values = _destinations(evidence)
    return bool(values) and all(values)


def _repeated_copy(evidence, roster):
    """Resolve only whether two sole Copy to fields repeat, never who should receive a fax."""
    fields = [m for m in evidence if m["role"] in DESTINATIONS | UNRESOLVED | {"cover recipient"}]
    if not roster or len(fields) != 2 or fields[0]["page"] == fields[1]["page"]:
        return False
    originals = set()
    reread = set()
    for field in fields:
        text = field["text"]
        if field["role"] != "copy" or not TITLE.match(text):
            return False
        name = normalized_name(text)
        if not full_name(name) or len(name.split()) != 2:
            return False
        readings = field.get("readings", [])
        if len(readings) != 2 or not readings[0].isalpha() or readings[0] != readings[1]:
            return False
        if _resolve(text, roster)["status"] not in ("unmatched", "suggested"):
            return False
        originals.add(name)
        reread.add(readings[0].casefold() + " " + name.split()[1])
    if len(originals) != 2 or len(reread) != 1 or not reread <= originals:
        return False
    # Restrict recovery to one joined pair of letters in the given name.
    # Both models must already have read the longer form on both pages.
    short = (originals - reread).pop().split()[0]
    long = reread.pop().split()[0]
    return len(long) == len(short) + 1 and any(
        short[:i] == long[:i] and short[i + 1 :] == long[i + 2 :] for i in range(1, len(short) - 1)
    )


def allows_mrp(review):
    """Use the patient's own MRP only when there is no verified direct destination.

    An unresolved *additional* copy or contradictory addressing requires staff.
    A lone Copy to field is itself the addressee.
    """
    fields = _destinations(review["mentions"])
    return (
        ((fields is not None and len(fields) <= 1) or review.get("repeatedCopy", False))
        and review["status"] in ("unmatched", "suggested", "ambiguous")
        and not review.get("selected")
        and not review.get("reviewOnly")
    )


def review(evidence, roster):
    """Return a small, serializable review record. Similarity never grants a route."""
    result = _review(evidence, roster)
    if result["status"] == "conflict" and _repeated_copy(evidence, roster):
        # Keep both original spellings for audit. Do not select a physician
        # from a corrected or approximate name, even if a candidate is close.
        result.update(status="unmatched", repeatedCopy=True)
        return result
    # An unresolved CC prevents completion and any copy. A separately verified
    # addressee can still receive the held fax. Keep all cover and conflict checks.
    if not result["selected"] and any(m["role"] == "copy" for m in evidence):
        direct = _review([m for m in evidence if m["role"] != "copy"], roster)
        if direct["selected"]:
            result["reviewOnly"] = direct["selected"]
    return result


def _review(evidence, roster):
    values = _destinations(evidence)
    result = dict(mentions=evidence, selected="", candidates=[], status="unmatched")
    if values is None:
        result["status"] = "conflict"
        return result
    if not values or not all(values):
        return result
    if roster is None:
        result["status"] = "skipped"
        return result
    result.update(_resolve(values[0], roster))
    if len(values) == 2:
        copy = _resolve(values[1], roster)
        result["copyCandidates"] = copy["candidates"]
        if not copy["selected"]:
            # Never complete a partial assignment or substitute a default copy.
            result.update(selected="", status=copy["status"])
        elif result["selected"]:
            result["explicitCopy"] = True
            if copy["selected"] != result["selected"]:
                result["copy"] = copy["selected"]
    return result


def _resolve(value, roster):
    result = dict(selected="", candidates=[], status="unmatched")
    query = normalized_name(value)
    ranked = []
    for person in roster:
        match = _rank(value, query, person)
        if match:
            method, score = match
            ranked.append(
                dict(
                    providerNo=person["providerNo"],
                    name=person["firstName"] + " " + person["lastName"],
                    method=method,
                    score=score,
                )
            )
    if not ranked:
        return result

    def order(candidate):
        exact = candidate["method"] in {"code", "name", "alias"}
        return (not exact, -candidate["score"])

    ranked.sort(key=lambda c: (*order(c), c["providerNo"]))
    result["candidates"] = ranked[:3]
    top = ranked[0]
    # Distinct directory entries that differ only by accent or punctuation
    # cannot be separated reliably when scanning a fax.
    if top["method"] == "homonym" or (
        len(ranked) > 1
        and (
            order(top) == order(ranked[1])
            or (top["method"] != "code" and ranked[1]["score"] == 100)
        )
    ):
        result["status"] = "ambiguous"
    elif top["method"] in {"code", "name", "alias"}:
        result.update(status="exact", selected=top["providerNo"])
    else:
        result["status"] = "suggested"
    return result
