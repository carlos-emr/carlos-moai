"""Local clinician evidence. Only explicit, unique, exact destinations can be selected."""

import re
import unicodedata
from functools import lru_cache

from rapidfuzz import fuzz
from rapidfuzz.distance import DamerauLevenshtein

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
# A labelled column can follow a health number and version on the same line.
PANEL_END = re.compile(r"\d[ .|’‘'·]*[A-Za-z]{2}[ .|’‘'·]*$")
DESTINATIONS = {"copy", "recipient"}
TITLE = re.compile(r"^(?:dr|dre|docteur|docteure)(?:[.,:]+\s*|\s+)", re.I)
DEGREE = re.compile(r",?\s+m\.?d\.?$", re.I)


@lru_cache(maxsize=1)
def _patterns():
    # Keep spaCy in the extraction worker. The authorized lookup only needs strings.
    import spacy
    from spacy.matcher import PhraseMatcher

    nlp = spacy.blank("xx")
    matcher = PhraseMatcher(nlp.vocab, attr="LOWER")
    for role, phrases in LABELS.items():
        matcher.add(role, [nlp.make_doc(phrase) for phrase in phrases])
    return nlp, matcher


def mentions(text, page):
    """Find labelled roles, including multiple fields on a single OCR line."""
    from spacy.util import filter_spans

    nlp, matcher = _patterns()
    follows_destination = False
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        if follows_destination and TITLE.match(re.sub(r"^(?:and|et|&)\s+", "", line, flags=re.I)):
            # A second physician on a wrapped line is a conflict, never a new route.
            yield {"page": page, "role": "continuation", "text": line[:120]}
        doc = nlp.make_doc(line)
        labels = filter_spans(matcher(doc, as_spans=True))
        fields = []
        for label in labels:
            before, after = line[: label.start_char].strip(), line[label.end_char :]
            if label.text.casefold() in {"from", "to", "attention", "attn"} and (
                (before and not before.endswith("|")) or not after.lstrip().startswith(":")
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


def extract(pages, cover):
    """A physician on the cover can contradict, but never supply, a route."""
    evidence = []
    for page, data in enumerate(pages, 1):
        is_cover = cover(data["text"])
        for field in mentions(data["text"], page):
            if is_cover:
                if field["role"] not in DESTINATIONS or not TITLE.match(field["text"]):
                    continue
                field["role"] = "cover recipient"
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


def destinations(evidence):
    fields = {m["text"] for m in evidence if m["role"] in DESTINATIONS}
    if fields:
        fields.update(
            m["text"] for m in evidence if m["role"] in {"cover recipient", "continuation"}
        )
    return fields


def review(evidence, roster):
    """Return a small, serializable review record. Similarity never grants a route."""
    values = destinations(evidence)
    result = dict(mentions=evidence, selected="", candidates=[], status="unmatched")
    if len(values) > 1:
        result["status"] = "conflict"
        return result
    if not values or not (value := values.pop()):
        return result
    if roster is None:
        result["status"] = "skipped"
        return result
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
