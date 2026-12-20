# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Read explicit attention instructions without interpreting clinical values."""

import re

from .mail import fold

# Only a positive mark counts. Empty and damaged checkbox outlines often
# look like "[1", "[]" or "{]" on faxes. A marked item can follow an empty one.
BOX = re.compile(
    r"(?P<box>[\[({][ x1it✓✔]{0,3}[\])}]?|[\])}☐☑☒])[ .:|]*"
    r"(?P<word>urgent(?:e|ly)?|stat|critical|critique|abnormal|anormal[e]?)\b"
)
NEGATED = re.compile(
    r"\b(?:non|not|no|never|pas|aucun[e]?|sans)[ -]+"
    r"(?:(?:an?|de|d['’]|clinically|longer|marked|considered|evidence of|significant)\s*){0,3}"
    r"(?:urgent\w*|stat|critical|critique|abnormal\w*|anormal\w*)\b"
)
CONTEXT = re.compile(
    r"\b(?:critical view of safety|(?:would warrant|that require|if you need) urgent"
    r"|urgent care (?:centre|center|clinic)|urgent (?:contact information|if|only if)|stat dose)\b"
)
NEGATIVE_OPTION = re.compile(
    r"\b(?:urgent[e]?|stat|critical|critique|abnormal|anormal[e]?)[ :\-]+(?:no|non|false|none)\b"
)
SIGNALS = {
    "critical": re.compile(
        r"\b(?:critical (?:lab |test )?(?:result|finding|value|alert)s?|panic value|"
        r"(?:resultat|valeur|alerte)s? critiques?|priority[ :]+critical)\b|^(?:critical|critique)$"
    ),
    "urgent": re.compile(
        r"\b(?:urgent(?:e|ly)?|stat|asap|immediate (?:review|attention|action) required|"
        r"before (?:the )?next (?:dose|medication round)|avant la prochaine (?:dose|prise))\b"
    ),
    "abnormal": re.compile(
        r"\b(?:abnormal (?:test |lab )?(?:results?|findings?|report)|"
        r"(?:results?|status|flag|impression)[ :\-]+abnormal|"
        r"(?:resultat|constat)s? anorma(?:l|le|ux))\b|^abnormal$"
    ),
}
CHANGED = re.compile(
    r"\b(?:corrected|amended|cancelled|addendum|preliminary|preliminaire|corrige\w*|"
    r"annule\w*|recall|exception notice|rejected|specimen unsuitable|clotted sample)\b"
)
CHANGE_NOTE = "Check report changes, recall or status during clinical review"


def _box(match):
    if re.search(r"[x✓✔☑☒]", match["box"]):
        label = match["word"]
        if label in ("abnormal", "anormal", "anormale"):
            return " flag: abnormal"
        if label in ("critical", "critique"):
            return " priority: critical"
        return " " + label
    return " "


def detect(pages):
    """Return the strongest instruction, its page and a separate change advisory."""
    lines = []
    changed = False
    for page, data in enumerate(pages, 1):
        text = fold(data["text"])
        changed |= bool(CHANGED.search(text.replace("corrected visual acuity", "")))
        text = NEGATIVE_OPTION.sub(" ", BOX.sub(_box, text))
        # Preserve standalone labels but account for wrapped instructions.
        text = re.sub(
            r"(?<=would warrant)\s+|(?<=that require)\s+|(?<=before the next)\s+", " ", text
        )
        for line in text.splitlines():
            line = " ".join(line.strip(" |").split())
            lines.append((page, CONTEXT.sub(" ", NEGATED.sub(" ", line))))
    for kind, pattern in SIGNALS.items():
        for number, line in lines:
            if found := pattern.search(line):
                return kind, (number, found.group()), changed
    return "", None, changed
